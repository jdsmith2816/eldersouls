"""Compile optional-property guards for the spectre's script errors.

Mihail effects reuse SprigganFXSCRIPT and fill only the property that effect uses.
USSEP 4.2.4b's script still calls Play, Stop, PlayIdle and Cast on the rest.
defaultGhostScript adds pGhostAbilityNew before the filled resist ability, so a
missing first property aborts OnLoad. Both states are legitimate empty properties.
The guards skip those calls and leave every filled call, wait and KillFX event as they are.

The builder reads hash-pinned inputs and writes only PEX under .scratch/creature-fixes/mod.
It does not install. python tools/upgrade/apply.py installs the mod after this build.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, local_path
from wjlib import BsaReader

OUT = ROOT / ".scratch/creature-fixes"
MOD = OUT / "mod"

USSEP_BSA = MO2 / "mods/Unofficial Skyrim Special Edition Patch/Unofficial Skyrim Special Edition Patch.bsa"
USSEP_BSA_SHA256 = "0ef8a1c4afee73adbf28c5c678e2bfe4ac4b2c572bd1f65f2b0b1fc00021c367"
SPRIGGAN_MEMBER = "scripts\\source\\sprigganfxscript.psc"
SPRIGGAN_SHA256 = "cc76f27aee4836856d56ac822ce4c545d30389c1850ea9af57826bfd4a00bbdb"
GHOST_SOURCE = ROOT / ".scratch/stock-1170/Data/Source/Scripts/defaultGhostScript.psc"
GHOST_SHA256 = "33432220a4451feb564b16449c0a7e52341824b585c463e42dc5fbca27b3e0d9"

SPRIGGAN_EDITS = (
    (
        "\t\t\tif( selfRef.Is3DLoaded() )\n"
        "\t\t\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n",
        "\t\t\tif( selfRef.Is3DLoaded() && SprigganFXAttachEffect != None )\n"
        "\t\t\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n",
    ),
    (
        "\tEvent OnEffectFinish(Actor akTarget, Actor akCaster)\n"
        "\t\tSprigganFXAttachEffect.Stop(selfRef)\n"
        "\tendEvent\n",
        "\tEvent OnEffectFinish(Actor akTarget, Actor akCaster)\n"
        "\t\tif( SprigganFXAttachEffect != None )\n"
        "\t\t\tSprigganFXAttachEffect.Stop(selfRef)\n"
        "\t\tEndIf\n"
        "\tendEvent\n",
    ),
    (
        "\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n"
        "\t\tselfRef.PlaySubGraphAnimation( \"Revive\" )\n",
        "\t\tif( SprigganFXAttachEffect != None )\n"
        "\t\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n"
        "\t\tEndIf\n"
        "\t\tselfRef.PlaySubGraphAnimation( \"Revive\" )\n",
    ),
    (
        "\t\twait(10.0)\n"
        "\t\tSprigganFXAttachEffect.Stop(selfRef)\t\n",
        "\t\twait(10.0)\n"
        "\t\tif( SprigganFXAttachEffect != None )\n"
        "\t\t\tSprigganFXAttachEffect.Stop(selfRef)\n"
        "\t\tEndIf\n",
    ),
    (
        "\t\tif aeCombatState == 1\n"
        "\t\t\tselfRef.playIdle(FFselfIdle)\n"
        "\t\t\tutility.wait(3.0)\n"
        "\t\t\t\n"
        "\t\t\t;USKP 2.0.1 - If the 3D isn't loaded, don't cast.\n"
        "\t\t\tif( selfRef.Is3DLoaded() )\n"
        "\t\t\t\tcrSprigganCallCreatures.cast(selfRef,selfRef)\n"
        "\t\t\tEndIf\n",
        "\t\tif aeCombatState == 1\n"
        "\t\t\tif( FFselfIdle != None )\n"
        "\t\t\t\tselfRef.playIdle(FFselfIdle)\n"
        "\t\t\tEndIf\n"
        "\t\t\tutility.wait(3.0)\n"
        "\t\t\t\n"
        "\t\t\t;USKP 2.0.1 - If the 3D isn't loaded, don't cast.\n"
        "\t\t\tif( selfRef.Is3DLoaded() && crSprigganCallCreatures != None )\n"
        "\t\t\t\tcrSprigganCallCreatures.cast(selfRef,selfRef)\n"
        "\t\t\tEndIf\n",
    ),
    (
        "\t\t\tif( selfRef.Is3DLoaded() )\n"
        "\t\t\t\tcrSprigganHeal01.Cast(selfRef)\n",
        "\t\t\tif( selfRef.Is3DLoaded() && crSprigganHeal01 != None )\n"
        "\t\t\t\tcrSprigganHeal01.Cast(selfRef)\n",
    ),
)

GHOST_EDITS = (
    (
        "\t; // add on the abilities\n"
        "\tSELF.addSpell(pGhostAbilityNew)\n"
        "\tSELF.addSpell(pGhostResistsAbility)\n",
        "\t; // add on the abilities\n"
        "\tif( pGhostAbilityNew != None )\n"
        "\t\tSELF.addSpell(pGhostAbilityNew)\n"
        "\tEndIf\n"
        "\tif( pGhostResistsAbility != None )\n"
        "\t\tSELF.addSpell(pGhostResistsAbility)\n"
        "\tEndIf\n",
    ),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_of(data: bytes) -> str:
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def apply_edits(text: str, edits: tuple[tuple[str, str], ...], label: str) -> str:
    for old, new in edits:
        count = text.count(old)
        if count != 1:
            raise ValueError(f"{label} expected one match, found {count}")
        text = text.replace(old, new, 1)
    return text


def patch_spriggan(text: str) -> str:
    return apply_edits(text, SPRIGGAN_EDITS, "SprigganFXSCRIPT")


def patch_ghost(text: str) -> str:
    return apply_edits(text, GHOST_EDITS, "defaultGhostScript")




def compile_one(source: Path, output: Path) -> None:
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    flags = ROOT / "tools/fix/rom/Classic.flg"
    imports = ROOT / ".scratch/stock-1170/Data/Source/Scripts"
    output.mkdir(parents=True, exist_ok=True)
    include = f"{source.parent};{imports}"
    command = [str(compiler), source.name, "-optimize", f"-i={include}", f"-o={output}", f"-f={flags}"]
    result = subprocess.run(command, cwd=source.parent, capture_output=True, text=True)
    log = result.stdout + result.stderr
    (output / (source.stem + ".log")).write_text(log, encoding="utf-8")
    if result.returncode or "0 error(s)" not in log or "0 warning(s)" not in log:
        raise SystemExit(log or f"compiler exit {result.returncode}")


def compiled_object(data: bytes, name: str) -> dict:
    sys.path.insert(0, str(ROOT / "tools/fix"))
    from serana.pex import read_pex
    objects = read_pex(data)
    row = objects.get(name.casefold())
    if row is None:
        raise ValueError(f"Compiled script is not {name}: {sorted(objects)}")
    return row


def load_sources() -> tuple[str, str]:
    bsa_hash = sha256(USSEP_BSA.read_bytes())
    if bsa_hash != USSEP_BSA_SHA256:
        raise ValueError(f"USSEP BSA hash changed: {bsa_hash}")
    reader = BsaReader(USSEP_BSA)
    try:
        spriggan = reader.read(SPRIGGAN_MEMBER)
    finally:
        reader.close()
    if sha256(spriggan) != SPRIGGAN_SHA256:
        raise ValueError("USSEP SprigganFXSCRIPT.psc hash changed")
    ghost = GHOST_SOURCE.read_bytes()
    if sha256(ghost) != GHOST_SHA256:
        raise ValueError("defaultGhostScript.psc hash changed")
    return text_of(spriggan), text_of(ghost)


def build() -> dict:
    spriggan, ghost = load_sources()
    patched = {
        "SprigganFXSCRIPT.psc": patch_spriggan(spriggan),
        "defaultGhostScript.psc": patch_ghost(ghost),
    }
    if "SprigganFXAttachEffect.Play(selfRef, -1)" not in patched["SprigganFXSCRIPT.psc"]:
        raise ValueError("Spriggan guard dropped the filled Play call")
    if "selfRef.PlaySubGraphAnimation( \"KillFX\" )" not in patched["SprigganFXSCRIPT.psc"]:
        raise ValueError("Spriggan guard changed the KillFX call")
    if "utility.wait(3.0)" not in patched["SprigganFXSCRIPT.psc"]:
        raise ValueError("Spriggan guard dropped the combat wait")
    source_dir = OUT / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    compiled = OUT / "compiled"
    scripts = MOD / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, text in patched.items():
        path = source_dir / name
        path.write_text(text, encoding="utf-8", newline="\n")
        compile_one(path, compiled)
        pex = compiled / (path.stem + ".pex")
        data = pex.read_bytes()
        if path.stem == "SprigganFXSCRIPT" and b"OnAnimationEvent" not in data:
            raise ValueError("Compiled SprigganFXSCRIPT lost the USSEP animation handler")
        row = compiled_object(data, path.stem)
        destination = scripts / pex.name
        destination.write_bytes(data)
        rows.append({"script": pex.name, "sha256": sha256(destination.read_bytes()),
                     "functions": sorted(row["functions"])})
    report = {"scripts": rows, "ussep_bsa": USSEP_BSA_SHA256, "spriggan_source": SPRIGGAN_SHA256,
              "ghost_source": GHOST_SHA256}
    (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def preflight(mo2, dry) -> None:
    report = build()
    if dry:
        print(f"would install {len(report['scripts'])} creature script guards")


def apply(mo2, dry) -> None:
    return None


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
