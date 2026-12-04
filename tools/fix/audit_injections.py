"""Compare injected FormIDs against the original masters and the Classic masters."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from injection_inventory import VANILLA, inventory
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from esp_records import read_plugin
from paths import ROOT


def key(record):
    return record["owner"].casefold(), record["id"]


def baseline_plugins(current, original):
    baseline = {row["name"].casefold(): row for row in inventory(original, "1. Elder Souls")["plugins"]}
    fallback = {}
    for path in (original / "mods").rglob("*"):
        if path.is_file() and path.suffix.casefold() in {".esp", ".esm", ".esl"}:
            fallback.setdefault(path.name.casefold(), path)
    for plugin in current["plugins"]:
        name = plugin["name"].casefold()
        if name in baseline:
            continue
        rel = Path(plugin["path"]).relative_to(current["lane"])
        path = original / rel
        if not path.is_file():
            path = fallback.get(name)
        if path is None or not path.is_file():
            raise ValueError(f"No original plugin baseline for {plugin['name']}")
        masters, records = read_plugin(path)
        baseline[name] = {"name": path.name, "path": str(path), "masters": masters,
                          "records": [{"owner": masters[fid >> 24] if fid >> 24 < len(masters) else path.name,
                                       "id": fid & 0xffffff, "type": tag, "editorId": edid}
                                      for tag, fid, edid in records]}
    return baseline


def audit(current, baseline):
    old_definitions = {name: {key(r): r for r in p["records"]} for name, p in baseline.items()}
    current_plugins = {p["name"].casefold(): p for p in current["plugins"]}
    current_definitions = {name: {key(r): r for r in p["records"]} for name, p in current_plugins.items()}
    vanilla = {name.casefold() for name in VANILLA}
    # Dawnguard and Update themselves inject vanilla-owned forms. Those are official.
    official = {key(r) for name in vanilla for r in baseline[name]["records"]}
    current_official = {key(r): r for name in vanilla for r in current_plugins[name]["records"]}
    rows = []
    for name, p in current_plugins.items():
        if name in vanilla:
            continue
        for record in p["records"]:
            owner = record["owner"].casefold()
            ident = key(record)
            if owner == name or ident in official or ident in old_definitions.get(owner, {}):
                continue
            target = current_definitions.get(owner, {}).get(ident)
            if owner in vanilla:
                target = current_official.get(ident, target)
            # An AE-native override of a new master record is not an old injection.
            if target and ident not in old_definitions[name] and target["type"] == record["type"]:
                continue
            rows.append({"plugin": p["name"], **record,
                         "status": "COLLISION" if target else "NEW-INJECT-SAFE", "currentMasterRecord": target})
    return {"pluginCount": len(current_plugins), "missingInactiveOutputs": current["missing"],
            "collisions": [r for r in rows if r["status"] == "COLLISION"], "injections": rows,
            "baselineFiles": [{"plugin": p["name"], "path": str(p["path"]),
                               "sha256": hashlib.sha256(Path(p["path"]).read_bytes()).hexdigest()}
                              for p in baseline.values()]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=ROOT / "MO2")
    parser.add_argument("--original", type=Path, default=ROOT / "lanes" / "original")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    current = inventory(args.lane.resolve(), "1. Elder Souls")
    current["lane"] = args.lane.resolve()
    baseline = baseline_plugins(current, args.original.resolve())
    result = audit(current, baseline)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Audited {result['pluginCount']} plugins; {len(result['injections'])} injected occurrences; {len(result['collisions'])} colliding occurrences")
    for row in result["collisions"]:
        print(f"COLLISION {row['plugin']}: {row['owner']}:{row['id']:06X} {row['type']} {row['editorId']}")
    return bool(result["collisions"])


if __name__ == "__main__":
    raise SystemExit(main())
