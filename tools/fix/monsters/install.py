"""Install verified source/merged artifacts only into a closed selected lane."""
from __future__ import annotations

import argparse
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
from paths import MO2, MAIN, instance_path, instance_processes

WORK = ROOT / ".scratch/monsters-fix/build"
INSTALLED = ROOT / ".scratch/monsters-fix/installed.json"
MERGED = "mods/Monsters Merged/Monsters Merged.esp"
ORIGINAL_MERGED_SHA256 = "e69d32973c0c1c9897bb2f166f7290f31adee7ae3214b67cca5b3b04eac930f3"


def installed() -> dict[str, str]:
    """Target -> hash of the build output this installer last wrote there."""
    return json.loads(INSTALLED.read_text()) if INSTALLED.exists() else {}


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def merged_input(lane: Path) -> dict:
    """Identify the unchanged 1.5.3 merge or an exact output recorded by this installer."""
    digest = sha(lane / MERGED)
    if digest == ORIGINAL_MERGED_SHA256:
        return {"sha256": digest, "builder": "original 1.5.3"}
    if installed().get(MERGED) != digest:
        raise ValueError("Monsters Merged differs from both the original and the monster installation receipt")
    return {"sha256": digest, "builder": "tools/fix/monsters", "receipt": str(INSTALLED)}


def preflight(lane: Path = MO2, dry: bool = False) -> list[dict]:
    if not dry and instance_processes(lane):
        raise ValueError("Close MO2 and Skyrim before installing Monsters fixes")
    report = json.loads((WORK / "report.json").read_text())
    if report.get("deterministic") is not True or report["referenceAudit"]["problems"]:
        raise ValueError("Run tools/fix/monsters/build.py --verify before installing")
    rows = json.loads((WORK / "install-plan.json").read_text())
    previous = installed()
    for row in rows:
        source, target = (ROOT / row["source"]).resolve(), (lane / row["target"]).resolve()
        if not source.is_relative_to(ROOT / ".scratch") or not target.is_relative_to(lane / "mods"):
            raise ValueError("Unsafe Monsters install-plan path")
        if sha(source) != row["after"] or sha(target) not in (row["before"], row["after"], previous.get(row["target"])):
            raise ValueError(f"Staged or installed source changed: {target}")
    downloads = instance_path(lane, "download_directory", MAIN / "downloads")
    archives = {r["file_id"]: r for r in json.loads((HERE / "restorations.json").read_text())}
    for row in archives.values():
        archive = downloads / row["archive"]
        meta = archive.with_name(archive.name + ".meta")
        if dry and (not archive.exists() or not meta.exists()):
            print(f"requires  published Nexus archive and metadata: {row['mod_id']}/{row['file_id']}")
            continue
        if not archive.exists() or sha(archive) != row["archive_sha256"]:
            raise ValueError("Publish the verified newer archives with restorations.py --publish-downloads first")
        ini = ConfigParser(interpolation=None)
        ini.read(meta, encoding="utf-8-sig")
        if (ini.get("General", "gameName", fallback="").casefold() != "skyrimse"
                or ini.getint("General", "modID", fallback=0) != row["mod_id"]
                or ini.getint("General", "fileID", fallback=0) != row["file_id"]):
            raise ValueError(f"Nexus download metadata differs: {meta}")
    return rows


def apply(lane: Path = MO2, dry: bool = False) -> None:
    rows = preflight(lane, dry)
    written = installed()
    for row in rows:
        target, source = lane / row["target"], ROOT / row["source"]
        current = sha(target)
        if current == row["after"]:
            continue
        if dry:
            print(f"records   {row['target']}")
            continue
        if instance_processes(lane):
            raise ValueError("MO2 or Skyrim started; no further records were written")
        backup = ROOT / ".scratch/monsters-fix/backups" / row["before"] / target.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        if current == row["before"] and not backup.exists():
            shutil.copyfile(target, backup)
        if current not in (row["before"], written.get(row["target"])) or sha(backup) != row["before"]:
            raise ValueError(f"Installed source changed during apply: {target}")
        pending = target.with_name(target.name + ".monsters-pending")
        shutil.copyfile(source, pending)
        if sha(pending) != row["after"]:
            raise ValueError(f"Staged copy differs: {pending}")
        pending.replace(target)
        written[row["target"]] = row["after"]
        INSTALLED.write_text(json.dumps(written, indent=2), encoding="utf-8")
        print(f"installed {row['target']}")
    if dry:
        print("register  exact zMerge source paths and inactive Monsters Merged - Fixes.esp input")
    else:
        subprocess.run([sys.executable, str(HERE / "merge_definition.py"), "stage", "--lane", str(lane),
                        "--out", str(WORK / "merge-definition"), "--install"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--lane", type=Path, default=MO2)
    args = parser.parse_args()
    apply(args.lane.resolve(), args.dry_run)
