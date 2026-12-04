"""Check the emitted RoM bindings against the compiled scripts that will win."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from wjlib import BsaReader


def verify(work: Path, instance: Path, assembler: Path, output_root: Path | None = None):
    evidence = work / "verification"
    bindings = json.loads((evidence / "bindings.json").read_text(encoding="utf-8"))
    names = {s["Name"].lower() for r in bindings for s in r["scripts"]}
    resolved = {}
    mods = [s[1:] for s in (instance / "profiles/1. Elder Souls/modlist.txt").read_text(encoding="utf-8-sig").splitlines() if s.startswith("+")]
    active = [s[1:].lower() for s in (instance / "profiles/1. Elder Souls/plugins.txt").read_text(encoding="utf-8-sig").splitlines() if s.startswith("*")]
    old_rom = "Reliquary of Myth - Artifact Overhaul"
    # Low to high BSA priority, then low to high loose priority.
    providers = []
    stock = instance / "Stock Game/Data"
    for path in stock.glob("*.bsa"):
        if path.stem.lower() in {"skyrim - misc", "update", "dawnguard", "hearthfires", "dragonborn"}:
            providers.append(path)
    bsas = {}
    for mod in reversed(mods):
        if mod != old_rom:
            for path in (instance / "mods" / mod).glob("*.bsa"):
                bsas[path.stem.lower()] = path
    for plugin in active:
        for stem in [Path(plugin).stem.lower(), Path(plugin).stem.lower() + " - textures"]:
            if stem in bsas:
                providers.append(bsas[stem])
    output = (output_root or work / "out") / old_rom
    providers += [output / "Reliquary of Myth.bsa", output / "RoM - Dragon Priest Masks Pack.bsa"]
    for path in providers:
        archive = BsaReader(path)
        try:
            for name in names:
                member = "scripts\\" + name + ".pex"
                if member in archive.files:
                    resolved[name] = (archive.read(member), str(path) + "::" + member)
        finally:
            archive.close()
    for folder in [stock] + [instance / "mods" / mod for mod in reversed(mods) if mod != old_rom] + [output]:
        for path in (folder / "Scripts").glob("*.pex"):
            name = path.stem.lower()
            if name in names:
                resolved[name] = (path.read_bytes(), str(path))
    assembly = evidence / "pex"
    assembly.mkdir(parents=True, exist_ok=True)
    contracts = {}
    errors = []
    for name in sorted(names):
        if name not in resolved:
            errors.append(dict(script=name, error="No compiled provider"))
            continue
        data, provider = resolved[name]
        path = assembly / (name + ".pex")
        pas = path.with_name(name + ".disassemble.pas")
        if not path.exists() or path.read_bytes() != data or not pas.exists():
            path.write_bytes(data)
            result = subprocess.run([str(assembler), name, "-D", "-Q"], cwd=assembly, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
        text = pas.read_text(encoding="utf-8", errors="replace")
        props = {a.lower(): b.lower() for a, b in re.findall(r"^\s*\.property\s+(\S+)\s+(\S+)", text, re.M)}
        contracts[name] = dict(provider=provider, sha256=hashlib.sha256(data).hexdigest(), properties=props)
    nulls = []
    kind = {"ScriptObjectProperty": "object", "ScriptObjectListProperty": "object[]", "ScriptBoolProperty": "bool", "ScriptIntProperty": "int", "ScriptFloatProperty": "float", "ScriptStringProperty": "string"}
    for record in bindings:
        for script in record["scripts"]:
            name = script["Name"].lower()
            contract = contracts.get(name)
            if contract is None:
                continue
            for prop in script["properties"]:
                declared = contract["properties"].get(prop["Name"].lower())
                if declared is None:
                    errors.append(dict(plugin=record["plugin"], record=record["record"], script=name, property=prop["Name"], error="Bound property absent from compiled script"))
                elif prop["type"] in kind:
                    expected = kind[prop["type"]]
                    actual = declared if declared in {"bool", "int", "float", "string"} else ("object[]" if declared.endswith("[]") else "object")
                    if actual != expected:
                        errors.append(dict(plugin=record["plugin"], record=record["record"], script=name, property=prop["Name"], expected=expected, actual=declared))
                runtime_array = name == "rom_dpm_elementalhost_script" and prop["Name"] == "ROM_DPM_ElementalHost_ObjRefs"
                if "Null" in prop["links"] and not runtime_array:
                    nulls.append(dict(plugin=record["plugin"], record=record["record"], script=name, property=prop["Name"]))
    report = dict(scripts=contracts, errors=errors, null_object_bindings=nulls,
                  runtime_output_arrays=["ROM_DPM_ElementalHost_ObjRefs is filled by PlaceAtMe in OnEffectStart"])
    (evidence / "script-contracts.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Compiled script contracts: {len(contracts)}; errors: {len(errors)}; null object bindings: {len(nulls)}")
    if errors or nulls:
        raise ValueError("Papyrus binding verification failed; see script-contracts.json")


if __name__ == "__main__":
    verify(ROOT / ".scratch/groupb/rom", ROOT / "MO2", ROOT / "lanes/original/Stock Game/Papyrus Compiler/PapyrusAssembler.exe")
