"""Expose loaded BSA mesh winners as loose AllGUD scratch inputs.

xEdit's resource export can return zero-filled buffers for valid BSA entries.
Use its loading log for archive order and the repository's BSA reader for bytes.
Existing loose files always win and are never replaced.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT
from wjlib import BsaReader


def stage_meshes(data: Path, log: str) -> list[dict]:
    archives = list(dict.fromkeys(re.findall(
        r"Background Loader: \[([^\]]+\.bsa)\] Loading Resources\.", log, re.IGNORECASE)))
    if not archives:
        raise ValueError("No loaded BSAs found in the xEdit log")
    records = []
    for name in reversed(archives):
        if "/" in name or "\\" in name or ":" in name:
            raise ValueError(f"Expected a BSA filename: {name}")
        archive = BsaReader(data / name)
        try:
            for entry in archive.files:
                path = PurePosixPath(entry.replace("\\", "/"))
                if not path.parts or path.parts[0].casefold() != "meshes":
                    continue
                if ".." in path.parts or ":" in str(path):
                    raise ValueError(f"Unsafe BSA mesh path: {entry}")
                destination = data / path
                if destination.exists():
                    continue
                payload = archive.read(entry)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as stream:
                    stream.write(payload)
                records.append({"path": path.as_posix(), "archive": name,
                                "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()})
        finally:
            archive.close()
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / ".scratch/allgud/Data")
    parser.add_argument("--log", type=Path, default=ROOT / ".scratch/allgud/resources-native-log.txt")
    parser.add_argument("--receipt", type=Path, default=ROOT / ".scratch/allgud/archive-mesh-staging.json")
    args = parser.parse_args()
    if not args.data.resolve().is_relative_to(ROOT / ".scratch"):
        parser.error("Stage resources only into a physical Data view under .scratch")
    records = stage_meshes(args.data, args.log.read_text(encoding="utf-8-sig"))
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    print(f"Staged {len(records)} archive meshes without replacing loose winners")


if __name__ == "__main__":
    main()
