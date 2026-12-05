"""Compare noncanonical self-slot EFIDs with Mutagen, Original and the saved reference baseline."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
import monster_inventory as inventory
from tools.reconstruct.esp_edit import Plugin
from tools.reconstruct.paths import MAIN, ORIGINAL
from tools.upgrade import stale_forwards

NAME = "alchemyadjustments.esp"


def identity(fid, masters, name):
    index = fid >> 24
    owner = masters[index] if index < len(masters) else name
    return f"{fid & 0xffffff:06x}:{owner}".casefold()


def scan(instance, out, label):
    layout = inventory.scripts.release(instance, "1. Elder Souls")
    provider = next(row for row in layout["plugins"] if Path(row["path"]).name.casefold() == NAME)
    path = ROOT / provider["path"]
    plugin = Plugin(path)
    definitions = {identity(row.fid, plugin.masters, path.name): row.type for row in plugin.records()}
    rows = []
    for record in plugin.records():
        if record.type not in ("INGR", "ALCH", "SPEL", "ENCH", "SCRL"):
            continue
        effects = [inventory.u32(value) for tag, value in record.subs if tag == b"EFID"]
        if not any(value >> 24 > len(plugin.masters) for value in effects):
            continue
        rows.append(dict(record=identity(record.fid, plugin.masters, path.name), edid=record.text(b"EDID"), type=record.type,
            effects=[dict(raw=f"{value:08X}", slot=value >> 24, canonical=identity(value, plugin.masters, path.name),
                          beyond_self_slot=value >> 24 > len(plugin.masters),
                          defined_type=definitions.get(identity(value, plugin.masters, path.name))) for value in effects]))
    work = out / "reference-crosscheck"
    work.mkdir(exist_ok=True)
    typed, _ = stale_forwards.export([path], {row["record"] for row in rows}, work, label)
    typed_rows = next(iter(typed.values()), {})
    for row in rows:
        exported = typed_rows[row["record"]]
        row["typed_effects"] = [effect["BaseEffect"]["$form"].casefold() for effect in exported["fields"]["Effects"]]
        row["raw_resolution_matches_typed"] = row["typed_effects"] == [effect["canonical"] for effect in row["effects"]]
    return dict(path=provider["path"], sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                header=dict(flags=plugin.header.flags, raw_hex=plugin.header.raw.hex(), hedr=(plugin.header.get(b"HEDR") or b"").hex(),
                            masters=[dict(slot=index, plugin=name) for index, name in enumerate(plugin.masters)],
                            canonical_self_slot=len(plugin.masters)), records=rows)


def audit(data, out):
    current, original = scan(MAIN, out, "classic"), scan(ORIGINAL, out, "original")
    baseline_path = ROOT / ".scratch/groupb/combined/applied-references.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    keys = {row["record"] for row in current["records"]}
    matched = [problem for problem in baseline["problems"] if problem["Record"].casefold() in keys and problem["Plugin"].casefold() == NAME]
    reaching = defaultdict(set)
    roots = defaultdict(set)
    for monster in data["monsters"]:
        for root in set(monster["death_items"]) | {item["item"] for item in monster["inventory"]}:
            leaves = data["leveled_lists"].get(root, [root])
            if not isinstance(leaves, list):
                continue
            for leaf in leaves:
                owner, local = leaf.rsplit(":", 1)
                key = local + ":" + owner
                if key in keys:
                    reaching[key].add(monster["id"])
                    roots[key].add((monster["id"], root))
    current_rows = {row["record"]: row for row in current["records"]}
    original_rows = {row["record"]: row for row in original["records"]}
    changes = []
    for key, row in current_rows.items():
        old = original_rows.get(key)
        changes.append(dict(record=key, equivalent_original=old is not None,
                            same_typed_effects=old is not None and row["typed_effects"] == old["typed_effects"],
                            current_raw_efids=[effect["raw"] for effect in row["effects"]],
                            original_raw_efids=[effect["raw"] for effect in old["effects"]] if old else None))
    concrete = [effect for row in current["records"] for effect in row["effects"] if effect["beyond_self_slot"]]
    malformed = [effect for effect in concrete if effect["defined_type"] != "MGEF"]
    result = dict(current=current, original=original, comparisons=changes,
        baseline=dict(path=inventory.scripts.relative(baseline_path), sha256=hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
                      problem_count=len(baseline["problems"]), matched_problems=matched),
        counts=dict(source_records=len(current["records"]), noncanonical_self_slot_efids=len(concrete),
                    distinct_effect_targets=len({effect["canonical"] for effect in concrete}), malformed_efids=len(malformed),
                    typed_resolution_mismatches=sum(not row["raw_resolution_matches_typed"] for row in current["records"])),
        loot_reach=[dict(record=key, monsters=len(reaching[key]), monster_root_pairs=len(roots[key])) for key in sorted(keys)],
        conclusion="Non-master FormID slots resolve to the current plugin in the typed reader. These raw slot values are not missing masters. A shared ingredient is counted once as a source record, separately from the number of loot roots reaching it. No runtime effect has been tested.")
    inventory.save(out / "reference-crosscheck.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/monster-sweep")
    args = parser.parse_args()
    data = json.loads((args.out / "inventory.json").read_text(encoding="utf-8"))
    result = audit(data, args.out)
    print(json.dumps(result["counts"]))


if __name__ == "__main__":
    main()
