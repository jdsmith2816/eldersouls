"""Compare generated dungeon keywords with the winning bed inventory."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=ROOT / ".scratch/death-audit/inventory.json")
    parser.add_argument("--records", type=Path, default=ROOT / ".scratch/death-audit/scan-cache.json")
    parser.add_argument("--guard-records", type=Path, default=ROOT / ".scratch/death-fix/plugin/guard-records.json")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/death-fix")
    args = parser.parse_args()
    beds = json.loads(args.inventory.read_text())["beds"]
    records = json.loads(args.records.read_text())["records"]
    keywords = json.loads(args.guard_records.read_text())["keywords"]
    blocked = {row["id"]: row["edid"] for row in keywords if row["blocked"]}
    homes = {row["id"] for row in keywords if row["edid"] == "LocTypePlayerHouse"}
    rows = []
    for bed in beds:
        location_id = bed.get("location") or bed.get("cell_location")
        location = records.get(location_id, {})
        location_keywords = set(location.get("KWDA", []))
        matches = location_keywords & blocked.keys()
        if not matches or location_keywords & homes:
            continue
        if not bed.get("readme_candidate") and bed.get("category") not in ("player-home", "rentable-inn"):
            continue
        rows.append({"bed": bed["id"], "cell": bed["cell"], "name": bed.get("cell_full") or bed.get("cell_edid"),
                     "category": bed["category"], "location": location_id, "location_edid": location.get("edid"),
                     "blocked_keywords": [blocked[key] for key in sorted(matches)]})
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"runtime_verified": False, "blocked_candidate_beds": rows,
              "method": "Winning bed reference or cell location, direct location keywords, with LocTypePlayerHouse exemption."}
    (args.out / "checkpoint-keywords.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Dungeon-keyword checkpoint exclusions", "",
             "This is a static comparison with the winning bed inventory, not an in-game ownership result.", "",
             "| Place | Bed | Category | Location | Dungeon keywords |", "|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['name']} | `{row['bed']}` | {row['category']} | `{row['location_edid']}` | {', '.join(row['blocked_keywords'])} |")
    if not rows:
        lines += ["", "No owned, rented, or home candidate in the inventory is excluded by the generated keyword rule."]
    (args.out / "checkpoint-keywords.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Dungeon keyword rule excludes {len(rows)} conditional candidate beds; see checkpoint-keywords.md")


if __name__ == "__main__":
    main()
