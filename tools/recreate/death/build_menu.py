"""Patch Dear Diary's training movie into the Death skill-allocation panel."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2

INPUT_SHA256 = "760cbd360cea6b89193bda15bbfa6410a5456b1684e6766c739f9b5cfe6831ca"


def build(ffdec: Path, output: Path, export: Path | None = None):
    source = MO2 / "mods/Dear Diary/interface/trainingmenu.swf"
    if hashlib.sha256(source.read_bytes()).hexdigest() != INPUT_SHA256:
        raise ValueError("Expected the installed Dear Diary 3.0 training movie")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-onerror", "abort"]
    with tempfile.TemporaryDirectory(prefix="es-death-panel-") as tmp:
        imports = Path(tmp) / "scripts"
        frame = imports / "frame_1"
        frame.mkdir(parents=True)
        shutil.copyfile(HERE / "src/TrainingPanel.as", frame / "DoAction.as")
        result = subprocess.run(command + ["-importScript", str(source), str(output.resolve()), str(imports)],
                                capture_output=True, text=True)
        (output.parent / "menu-build.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        print(result.stdout + result.stderr)
        result.check_returncode()
    spec = importlib.util.spec_from_file_location("diary_patch", ROOT / "tools/recreate/csf-ui/build.py")
    diary = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(diary)
    before, after = diary.tags(source), diary.tags(output)
    if len(before) != len(after):
        raise ValueError("Menu tag count changed")
    changes = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    if len(changes) != 1 or before[changes[0]][0] != 12:
        raise ValueError(f"Expected only the root DoAction to change, got {changes}")
    if export:
        export.mkdir(parents=True, exist_ok=True)
        subprocess.run(command + ["-export", "script", str(export.resolve()), str(output.resolve())], check=True,
                       stdout=subprocess.DEVNULL)
    audit = {"input_sha256": INPUT_SHA256, "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
             "changed_tags": changes, "non_script_tags_unchanged": True, "runtime_verified": False}
    audit["source_sha256"] = hashlib.sha256((HERE / "src/TrainingPanel.as").read_bytes()).hexdigest()
    (output.parent / "menu.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/death-fix/menu/eldersouls_training.swf")
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    build(args.ffdec, args.out, args.export)


if __name__ == "__main__":
    main()
