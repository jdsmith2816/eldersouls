"""Inventory release plugins, every configured merge input, and their transitive masters."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from esp_records import read_plugin
from paths import ROOT

VANILLA = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")


def inventory(lane: Path, profile: str) -> dict:
    priorities = (lane / "profiles" / profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    enabled = [lane / "mods" / line[1:] for line in priorities if line.startswith("+")]
    inactive = [lane / "mods" / line[1:] for line in priorities if line.startswith("-")]
    providers = {}
    # First entry wins. The overwrite directory beats enabled mods; game Data is last.
    for directory in [lane / "overwrite", *enabled, lane / "Stock Game" / "Data", *inactive]:
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if path.suffix.lower() in {".esp", ".esm", ".esl"}:
                providers.setdefault(path.name.casefold(), path)
    for directory in [*enabled, *inactive]:
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.is_file() and path.suffix.lower() in {".esp", ".esm", ".esl"}:
                providers.setdefault(path.name.casefold(), path)
    plugins = list(VANILLA)
    plugins.extend(line.lstrip("*") for line in (lane / "profiles" / profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line and not line.startswith("#"))
    merges = []
    for file in (lane / "tools" / "zEdit" / "profiles").glob("*/merges.json"):
        for merge in json.loads(file.read_text(encoding="utf-8-sig")):
            names = merge["loadOrder"]
            plugins.extend(names)
            plugins.append(merge["filename"])
            merges.append({"output": merge["filename"], "inputs": names})
    rows = {}
    missing = []
    for name in plugins:
        key = name.casefold()
        if key in rows:
            continue
        path = providers.get(key)
        if path is None:
            missing.append(name)
            continue
        masters, records = read_plugin(path)
        rows[key] = {"name": path.name, "path": str(path.resolve()), "masters": masters,
                     "records": [{"type": tag, "id": fid & 0xffffff, "owner": masters[fid >> 24] if fid >> 24 < len(masters) else path.name, "editorId": edid} for tag, fid, edid in records]}
        plugins.extend(masters)
    return {"plugins": list(rows.values()), "missing": sorted(set(missing)), "merges": merges}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=ROOT / "lanes" / "classic")
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = inventory(args.lane, args.profile)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Inventoried {len(data['plugins'])} plugins; {len(data['missing'])} missing inputs")
    for name in data["missing"]:
        print(f"MISSING {name}")


if __name__ == "__main__":
    main()
