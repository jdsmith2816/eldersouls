"""Stage pinned asset selections; optionally publish their archives and Nexus metadata to closed MO2."""
from __future__ import annotations

import argparse
from collections import defaultdict
from configparser import ConfigParser
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import SEVENZIP, DOWNLOADS, MO2, instance_processes
from write_metas import meta_lines


def publish_archive(row: dict, archive: Path) -> None:
    if instance_processes(MO2):
        raise ValueError("Close MO2 and Skyrim before publishing download archives")
    target = DOWNLOADS / archive.name
    meta = target.with_name(target.name + ".meta")
    if target.exists():
        with target.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != row["archive_sha256"]:
            raise ValueError(f"Existing download has different bytes: {target}")
    if meta.exists():
        ini = ConfigParser(interpolation=None)
        ini.read(meta, encoding="utf-8-sig")
        if (ini.get("General", "gameName", fallback="").casefold() != "skyrimse"
                or ini.getint("General", "modID", fallback=0) != row["mod_id"]
                or ini.getint("General", "fileID", fallback=0) != row["file_id"]):
            raise ValueError(f"Existing download metadata names another source: {meta}")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.with_name(target.name + ".monsters-pending")
        shutil.copyfile(archive, pending)
        pending.replace(target)
    if not meta.exists():
        state = {"State": {"$type": "NexusDownloader", "GameName": "SkyrimSpecialEdition",
                          "ModID": row["mod_id"], "FileID": row["file_id"],
                          "Name": archive.stem, "Version": row["version"]}}
        meta.write_bytes(("[General]\r\n" + "\r\n".join(meta_lines(state, None)) + "\r\n").encode("ascii"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, default=ROOT / ".scratch/monsters-fix/newer")
    parser.add_argument("--work", type=Path, default=ROOT / ".scratch/monsters-fix/restorations")
    parser.add_argument("--publish-downloads", action="store_true", help="copy the two verified archives and Nexus metas to MO2 downloads; requires closed MO2/Skyrim")
    args = parser.parse_args()
    work = args.work.resolve()
    if not work.is_relative_to(ROOT / ".scratch"):
        parser.error("--work must be under .scratch")
    groups = defaultdict(list)
    for row in json.loads((HERE / "restorations.json").read_text()):
        groups[row["file_id"]].append(row)
    report = {}
    for file_id, rows in groups.items():
        archive = args.archive_root / rows[0]["archive"]
        with archive.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != rows[0]["archive_sha256"]:
            raise ValueError(f"Pinned archive changed: {archive}")
        if args.publish_downloads:
            publish_archive(rows[0], archive)
        for row in rows:
            result = subprocess.run([str(SEVENZIP), "x", "-so", str(archive), row["member"]], capture_output=True, check=True)
            digest = hashlib.sha256(result.stdout).hexdigest()
            if digest != row["sha256"]:
                raise ValueError(f"Pinned archive member changed: {row['member']}")
            target = work / str(file_id) / "dist" / row["data_path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(result.stdout)
            report[f"{file_id}/{row['data_path']}"] = digest
    (work / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Staged {len(report)} verified asset-only files at {work}"
          + ("; published the two Nexus archives and metadata" if args.publish_downloads else "; no instance files changed"))


if __name__ == "__main__":
    main()
