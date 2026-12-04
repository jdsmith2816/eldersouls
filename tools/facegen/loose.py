"""Hide loose FaceGen targets before CK launch, then restore their original bytes.

MO2 writes an existing loose path back into its provider. Move source faces out of
all mods and Stock Game/Data while the lane is closed so exports go to overwrite.
The generation output in overwrite is never hidden or restored by this command.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import GAME, MO2, ORIGINAL, ROOT, instance_processes
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dev"))
from lane import tool_processes


PREFIXES = (
    Path("meshes/actors/character/facegendata/facegeom"),
    Path("textures/actors/character/facegendata/facetint"),
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["hide", "restore"])
    args = parser.parse_args()
    if MO2 == ORIGINAL or instance_processes() or tool_processes(MO2):
        raise SystemExit("Select the closed Classic instance (not lanes/original); close MO2, the game, and lane tools first.")
    state = ROOT / ".scratch" / "facegen"
    instance = MO2.relative_to(ROOT).as_posix()
    backup = state / "hidden" / instance
    index = backup / "manifest.json"
    manifest = json.loads(index.read_text()) if index.exists() else {"instance": instance, "status": "restored", "files": []}
    if manifest["instance"] != instance:
        raise SystemExit("The loose FaceGen backup belongs to a different instance.")
    if args.action == "hide":
        targets = set()
        for stem in ["SynthNPCsWithFaces", "FaceGenChildren", "FaceGenAstridEnd"]:
            for target in json.loads((state / (stem + "-targets.json")).read_text()):
                targets.update(target[key].casefold() for key in ["nif", "dds"])
        rows = {row["path"].casefold(): row for row in manifest["files"]} if manifest["status"] == "hidden" else {}
        roots = [GAME / "Data", *[path for path in (MO2 / "mods").iterdir() if path.is_dir()]]
        for root in roots:
            for prefix in PREFIXES:
                folder = root / prefix
                if not folder.is_dir():
                    continue
                for source in folder.rglob("*"):
                    if not source.is_file() or source.relative_to(root).as_posix().casefold() not in targets:
                        continue
                    if not source.resolve().is_relative_to(MO2.resolve()):
                        raise SystemExit(f"Refusing a loose FaceGen path outside the lane: {source}")
                    relative = source.relative_to(MO2).as_posix()
                    key = relative.casefold()
                    row = {"path": relative, "sha256": digest(source)}
                    if key in rows and rows[key] != row:
                        raise SystemExit(f"Loose FaceGen changed during an unfinished hide: {source}")
                    rows[key] = row
        manifest = {"instance": instance, "status": "hidden", "files": sorted(rows.values(), key=lambda row: row["path"].casefold())}
    elif not index.exists():
        raise SystemExit("No loose FaceGen backup manifest exists for this lane.")

    for row in manifest["files"]:
        relative = Path(row["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise SystemExit(f"Invalid path in loose FaceGen backup: {relative}")
        source, hidden = MO2 / relative, backup / "files" / relative
        present = [path for path in [source, hidden] if path.exists()]
        if len(present) != 1 or not present[0].is_file() or digest(present[0]) != row["sha256"]:
            raise SystemExit(f"Refusing missing, changed, or conflicting original FaceGen: {source} / {hidden}")
    if args.action == "hide":
        save(index, manifest)
    moved = 0
    for row in manifest["files"]:
        relative = Path(row["path"])
        source, hidden = MO2 / relative, backup / "files" / relative
        origin, destination = (source, hidden) if args.action == "hide" else (hidden, source)
        if origin.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            origin.rename(destination)
            moved += 1
    if args.action == "restore":
        manifest["status"] = "restored"
        save(index, manifest)
    print(f"{args.action}: moved {moved} original loose FaceGen files; {len(manifest['files'])} hash-checked files in {index.relative_to(ROOT)}. Overwrite unchanged.")


if __name__ == "__main__":
    main()
