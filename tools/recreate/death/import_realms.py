"""Import reviewed realm policy without promoting the unproved door graph to a deny."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from domain_slots import load, order_by_slots, sync

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def normalized_window(window, domain):
    ends = list(window.get("end_events", [])) + list(window.get("exit_events", []))
    for key in ("end_event", "end_exclusive"):
        if key in window:
            ends.append(window[key])
    starts = list(window.get("entry_events", []))
    if "start" in window:
        starts.append(window["start"])
    return {"quest": window["quest"], "start_stages": sorted(set(starts)),
            "end_quest": window.get("end_quest", window["quest"]),
            "ends": sorted(set(ends)),
            "residence_release": domain == "vigilant-act3" or domain.startswith("zzzchmemoryquest"),
            "require_running": "IsRunning()" in window.get("predicate", ""),
            "door": None}


def import_policy(source):
    implementation = source["implementation"]
    corrections = json.loads((HERE / "realm_corrections.json").read_text(encoding="utf-8"))
    domains = {}
    for group in source["groups"]:
        if group["classification"] == "Returnable" and group["key"] != "apocrypha":
            continue
        key = group["key"]
        domains[key] = {"key": key, "name": group["name"],
            "worlds": sorted(corrections["memory_worlds"].get(key, group.get("worlds", []))),
            "locations": sorted(group.get("locations", [])),
            "cells": sorted(group.get("cells", [])),
            "quest_owned": key == "apocrypha", "owner_quest": None, "owner_alias": -1,
            "classification": group["classification"],
            "priority": 100 if key.startswith("zzzchmemoryquest") else 10,
            "windows": [normalized_window(w, key) for w in group.get("stage_windows", [])],
            "allow_after_release": key == "cidhna-mine",
            "confidence": group.get("confidence", ""),
            "checkpoint": None}
    owners = implementation["quest_owned_death"]
    reviewed_owners = {"Dragonborn.esm:016E21"} | {row["quest"] for row in corrections["recovery_owners"]}
    if set(owners) - reviewed_owners or "Dragonborn.esm:016E21" not in owners:
        raise ValueError("Review alias identity and spatial scope for every new quest recovery owner")
    domains["apocrypha"].update(owner_quest="Dragonborn.esm:016E21", owner_alias=0)
    for rule in implementation["conditional_rules"]:
        domain = domains[rule["domain"]]
        domain["windows"] = [normalized_window(w, rule["domain"]) for w in rule["windows"]]
    domains["kagrenac-chamber"]["windows"] = [{"quest": "Tools of Kagrenac.esp:21F221",
        "start_stages": [75], "end_quest": "Tools of Kagrenac.esp:21F221", "ends": [],
        "residence_release": False, "require_running": False, "door": "Tools of Kagrenac.esp:2144CD"}]

    for domain, cells in corrections.get("extra_domain_cells", {}).items():
        domains[domain]["cells"].extend(cells)
    explicit_cells = {cell: key for key, domain in domains.items() for cell in domain["cells"]}
    deny_cells = set(implementation["deny"]["cells"])
    interiors = {row["id"]: row for row in source["interiors"]}
    for cell in sorted(deny_cells):
        if cell in explicit_cells:
            continue
        row = interiors[cell]
        key = row.get("group")
        if key not in domains:
            raise ValueError(f"Named deny cell has no reviewed domain: {cell} ({key})")
        domains[key]["cells"].append(cell)

    foundry = {}
    for event in source["quest_gate_events"]:
        call = event["start_call"]
        if call["script"].lower() != "_lull_boiling_whistlingkingfight" or call["method"] != "Lock":
            continue
        if call["args"] != [True, False]:
            continue
        foundry[event["door"]] = event["source_cell"]
    if set(foundry) != {"WheelsOfLull.esp:18AB39", "WheelsOfLull.esp:18AB3E"}:
        raise ValueError("Review the foundry encounter's lock and boss-death release events")
    domains["lull-foundry-encounter"] = {"key": "lull-foundry-encounter",
        "name": "Whistling King's foundry encounter", "worlds": [], "locations": [],
        "cells": sorted(set(foundry.values())), "quest_owned": False, "owner_quest": None,
        "owner_alias": -1, "allow_after_release": False, "checkpoint": None,
        "classification": "Conditional", "priority": 100,
        "confidence": "Actual encounter door lock; boss death unlocks both doors",
        "windows": [{"quest": None, "start_stages": [], "end_quest": None, "ends": [],
                     "residence_release": False, "require_running": False, "door": door}
                    for door in sorted(foundry)]}

    cold = domains.pop("vigilant-act4")
    cold_worlds = {row["id"]: row for row in source["worldspaces"] if row.get("group") == "vigilant-act4"}
    main_world = cold_worlds["Vigilant.esm:06D275"]
    main = dict(cold, key="vigilant-coldharbour", worlds=[main_world["id"]],
                locations=["Vigilant.esm:06D7EA"], cells=[], windows=[])
    main["checkpoint"] = dict(main_world["checkpoint"]["placement"], enabled=True,
        offset_xyz=[128.0, 0.0, 0.0], navmesh_verified=False,
        entry_side_verified=False, before_boss_verified=False)
    domains[main["key"]] = main
    for world, row in sorted(cold_worlds.items()):
        if world == main_world["id"]:
            continue
        locations = corrections["segment_locations"][world]
        key = "vigilant-segment-" + world.split(":")[1].lower()
        domains[key] = dict(cold, key=key, name=row.get("name") or row["edid"],
                            worlds=[world], locations=locations, cells=[], windows=[])
    unknown = dict(cold, key="vigilant-unclassified-segment", name="Unclassified detached Coldharbour cell",
                   worlds=[], locations=[], cells=[], windows=[])
    for cell in cold["cells"]:
        row = interiors[cell]
        ancestors = set(row.get("location_ancestors", []))
        candidates = [d for d in domains.values() if d["key"].startswith("vigilant-segment-")
                      and ancestors.intersection(d["locations"])]
        if len(candidates) > 1:
            raise ValueError(f"Ambiguous Coldharbour segment: {cell}")
        if candidates:
            candidates[0]["cells"].append(cell)
        elif "Vigilant.esm:06D7EA" in ancestors or cell == main["checkpoint"]["cell"]:
            main["cells"].append(cell)
        else:
            unknown["cells"].append(cell)
    if unknown["cells"]:
        domains[unknown["key"]] = unknown

    for domain in domains.values():
        domain["cells"] = sorted(set(domain["cells"]))
        if not (domain["worlds"] or domain["locations"] or domain["cells"]):
            raise ValueError(f"Reviewed domain has no spatial identity: {domain['key']}")
    if len(domains) >= 128:
        raise ValueError("Domain count exceeds the Papyrus stack array contract")
    covered_cells = {cell for domain in domains.values() for cell in domain["cells"]}
    if not deny_cells.issubset(covered_cells):
        raise ValueError("A named cell deny was lost")
    for field, source_field in (("worlds", "worldspaces"), ("locations", "location_roots_include_descendants")):
        covered = {form for domain in domains.values() for form in domain[field]}
        if not set(implementation["deny"][source_field]).issubset(covered):
            raise ValueError(f"A named {field} deny was lost")
    table = load()
    ordered_domains = order_by_slots(domains.values(), table["domains"], lambda domain: domain["key"])
    ordered_owners = order_by_slots(corrections["recovery_owners"], table["recovery_owners"], lambda owner: owner["key"])
    sync([domain["key"] for domain in ordered_domains], [owner["key"] for owner in ordered_owners],
         [domain["key"] for domain in ordered_domains if domain.get("checkpoint") and domain["checkpoint"].get("enabled")])
    return {"schema_version": 1, "inventory_schema_version": source["schema_version"],
        "domains": ordered_domains,
        "recovery_owners": ordered_owners,
        "flag_allowlist": sorted(row["id"] for row in implementation["flag_allowlist"]),
        "unproved_fallback": {"enabled": False,
            "warning": implementation["conservative_fallback_deny"]["warning"],
            "world_count": len(implementation["conservative_fallback_deny"]["worldspaces"]),
            "cell_count": len(implementation["conservative_fallback_deny"]["cells"])},
        "other_checkpoints_enabled": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / ".scratch/death-audit/realms.json")
    parser.add_argument("--out", type=Path, default=HERE / "realm_policy.json")
    args = parser.parse_args()
    raw = args.source.read_bytes()
    result = import_policy(json.loads(raw))
    result["inventory_sha256"] = hashlib.sha256(raw).hexdigest()
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Imported {len(result['domains'])} domains and {len(result['flag_allowlist'])} world-flag exceptions")


if __name__ == "__main__":
    main()
