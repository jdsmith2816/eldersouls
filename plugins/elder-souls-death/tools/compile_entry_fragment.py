"""Compile one pinned entry-patch fragment without changing the installed instance."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from build_script_overrides import PLUGIN, ROOT, apply_patch, checked_input
from export_entry_source import prepare

sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT / "tools/recreate/death"))
from paths import MO2, local_path
from build_realm_policy import generate


def compile_fragment(fragment: Path, output: Path) -> dict:
    pins = json.loads(fragment.read_text(encoding="utf-8"))["scripts"]
    output.mkdir(parents=True, exist_ok=True)
    sources = output / "source"
    sources.mkdir(exist_ok=True)
    generated = output / "generated"
    generate(generated)
    declarations = [sources, generated, PLUGIN / "scripts/Source", ROOT / "tools/recreate/death/src",
                    MO2 / "mods/SKSE Scripts (1.6.1170)/Scripts/Source",
                    ROOT / ".scratch/stock-1170/Data/Source/Scripts",
                    MO2 / "mods/Papyrus Extender (1.6.1170)/Source/scripts"]
    prepared = []
    for pin in pins:
        provider = pin["winning_pex"]
        checked_input(provider["path"] + ("::" + provider["member"] if provider["member"] else ""),
                      pin["winning_pex_sha256"])
        raw = prepare(pin) if pin.get("upstream_export") else checked_input(
            pin["upstream_source"], pin["upstream_source_sha256"])
        original = raw.decode("utf-8-sig").replace("\r\n", "\n")
        patched = apply_patch(original, (PLUGIN / pin["patch"]).read_text(encoding="utf-8"))
        source = sources / Path(pin["output"]).with_suffix(".psc").name
        source.write_text(patched, encoding="utf-8", newline="\n")
        prepared.append(source)
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    flags = ROOT / "tools/fix/rom/Classic.flg"
    rows = []
    for source in prepared:
        command = [str(compiler), str(source), "-optimize", "-i=" + ";".join(map(str, declarations)),
                   "-o=" + str(output), "-f=" + str(flags)]
        result = subprocess.run(command, cwd=output, capture_output=True, text=True)
        text = result.stdout + result.stderr
        (output / (source.stem + ".log")).write_text(text, encoding="utf-8")
        print(text, end="")
        if result.returncode or "warning:" in text.lower():
            raise SystemExit(result.returncode or 1)
        pex = output / (source.stem + ".pex")
        rows.append({"source": source.relative_to(ROOT).as_posix(),
                     "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                     "pex_sha256": hashlib.sha256(pex.read_bytes()).hexdigest()})
    report = {"fragment": fragment.relative_to(ROOT).as_posix(), "scripts": rows}
    (output / "compile.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fragment", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    compile_fragment(args.fragment.resolve(), args.out.resolve())


if __name__ == "__main__":
    main()
