"""Compile the Death sources with the configured Creation Kit compiler."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, local_path
from build_realm_policy import generate
sys.path.insert(0, str(ROOT / "tools/fix/serana"))
from pex import read_pex


def check_entry_calls(source: Path, pex: Path) -> None:
    text = source.read_text(encoding="utf-8")
    text = re.sub(r';/.*?/;|;[^\n]*|\{[^}]*\}|"(?:\\.|[^"\\])*"', " ", text, flags=re.S)
    text = re.sub(r"\\[ \t]*\n", " ", text)
    expected = {name.casefold() for name in re.findall(r"\bESDeathEntry\s*\.\s*(\w+)\s*\(", text, re.I)}
    calls = {function for script in read_pex(pex.read_bytes()).values()
             for owner, function in script["calls"] if owner == "esdeathentry"}
    if missing := expected - calls:
        raise ValueError(f"{pex} does not contain the patched source's ESDeathEntry calls: {sorted(missing)}")


def compile_source(source: Path, output: Path, declarations: list[Path], compiler: Path, flags: Path) -> Path:
    imports = list(dict.fromkeys([source.parent.resolve(), *declarations]))
    command = [str(compiler), str(source), "-optimize", "-i=" + ";".join(map(str, imports)),
               "-o=" + str(output), "-f=" + str(flags)]
    pex = output / (source.stem + ".pex")
    pex.unlink(missing_ok=True)
    result = subprocess.run(command, cwd=output, capture_output=True, text=True)
    text = result.stdout + result.stderr
    (output / (source.stem + ".log")).write_text(text, encoding="utf-8")
    print(text, end="")
    if result.returncode or "warning:" in text.lower():
        raise SystemExit(result.returncode or 1)
    check_entry_calls(source, pex)
    return pex


def compile_scripts(output: Path, native_source: Path | None = None) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    generated = output.parent / "generated-source"
    realm = generate(generated)
    native_source = (native_source or ROOT / "plugins/elder-souls-death/scripts/Source/ESDeathNative.psc").resolve()
    subprocess.run([sys.executable, str(ROOT / "plugins/elder-souls-death/tools/build_script_overrides.py")], check=True)
    manifest_path = ROOT / ".scratch/death-entry/script-overrides.json"
    manifest_bytes = manifest_path.read_bytes()
    overrides = json.loads(manifest_bytes)
    for row in overrides["scripts"]:
        if row["output"].casefold() != ("Scripts/" + Path(row["source"]).stem + ".pex").casefold():
            raise ValueError("Unexpected override destination: " + row["output"])
    declarations = [generated, HERE / "src", native_source.parent,
                    MO2 / "mods/SKSE Scripts (1.6.1170)/Scripts/Source",
                    *(ROOT / path for path in overrides["declaration_roots"]),
                    ROOT / ".scratch/stock-1170/Data/Source/Scripts",
                    MO2 / "mods/Papyrus Extender (1.6.1170)/Source/scripts"]
    declarations = list(dict.fromkeys(declarations))
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    flags = ROOT / "tools/fix/rom/Classic.flg"
    rows = []
    owned = [*sorted((HERE / "src").glob("*.psc")), Path(realm["source"]), native_source]
    sources = [(source, True) for source in owned]
    sources += [(ROOT / row["source"], row["ship_source"]) for row in overrides["scripts"]]
    if len({source.stem.casefold() for source, _ in sources}) != len(sources):
        raise ValueError("Two sources would write the same PEX")
    for source, ship_source in sources:
        pex = compile_source(source, output, declarations, compiler, flags)
        rows.append({"source": source.relative_to(ROOT).as_posix(),
                     "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                     "pex_sha256": hashlib.sha256(pex.read_bytes()).hexdigest(),
                     "ship_source": ship_source})
    report = {"scripts": rows, "override_manifest": manifest_path.relative_to(ROOT).as_posix(),
              "override_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest()}
    (output / "compile.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/death-fix/compiled")
    parser.add_argument("--native-source", type=Path,
                        help="ESDeathNative.psc declaration override for a diagnostic plugin build")
    args = parser.parse_args()
    compile_scripts(args.out.resolve(), args.native_source)


if __name__ == "__main__":
    main()
