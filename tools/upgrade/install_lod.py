"""Mirror LOD working folders into the selected MO2 instance's combined LOD output mod.

Usage: ES_MO2=lanes/classic python tools/upgrade/install_lod.py [--dry-run] LAYER [LAYER ...]
Each LAYER is a folder under Outputs/LOD (xLODGen, TexGen, DynDOLOD). The mod ends up holding
exactly the union of the layers plus meta.ini; files present in no layer are removed. Files whose
size and modification time already match are not copied again, so reruns are cheap and converge.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ROOT, instance_processes

OUTPUTS = ROOT / "Outputs" / "LOD"
MOD = MO2 / "mods" / "Elder Souls - LOD Output"
KEEP = {"meta.ini"}


def inventory(folder: Path) -> dict[str, Path]:
    return {path.relative_to(folder).as_posix().casefold(): path
            for path in folder.rglob("*") if path.is_file()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layers", nargs="+")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and instance_processes(MO2):
        raise SystemExit("Close this lane through tools/dev/lane.py before installing LOD")

    wanted: dict[str, Path] = {}
    owner: dict[str, str] = {}
    overrides: list[dict] = []
    for layer in args.layers:
        folder = OUTPUTS / layer
        if not folder.is_dir() or not any(folder.iterdir()):
            raise SystemExit(f"Empty or missing layer: {folder}")
        for key, path in inventory(folder).items():
            if key in wanted:
                overrides.append({"file": key, "lost": owner[key], "winner": layer})
            wanted[key] = path
            owner[key] = layer

    present = inventory(MOD)
    copied = removed = 0
    for key, path in present.items():
        if key not in wanted and key not in KEEP:
            removed += 1
            if not args.dry_run:
                path.unlink()
    for key, source in wanted.items():
        target = MOD / source.relative_to(OUTPUTS / owner[key])
        old = present.get(key)
        stat = source.stat()
        if old is not None and old.stat().st_size == stat.st_size and int(old.stat().st_mtime) == int(stat.st_mtime):
            continue
        copied += 1
        if not args.dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            if old is not None and old != target:
                old.unlink()
            shutil.copy2(source, target)
    if not args.dry_run:
        for folder in sorted((p for p in MOD.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            if not any(folder.iterdir()):
                folder.rmdir()

    sizes = {layer: 0 for layer in args.layers}
    counts = {layer: 0 for layer in args.layers}
    for key, path in wanted.items():
        sizes[owner[key]] += path.stat().st_size
        counts[owner[key]] += 1
    summary = {"mod": str(MOD), "dry_run": args.dry_run, "copied": copied, "removed": removed,
               "files": len(wanted), "bytes": sum(sizes.values()),
               "winning_files": counts, "winning_bytes": sizes, "overrides": overrides}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
