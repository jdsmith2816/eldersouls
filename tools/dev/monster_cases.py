"""Build pinned, risk-ordered representatives for added monster bases."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

import monster_inventory as inventory
from tools.reconstruct.esp_edit import Record

ROOT = inventory.ROOT
BASE_MASTERS = {name.casefold() for name in inventory.BASE_MASTERS}
HUMANOID_PREFIX = "meshes/actors/character/"
TYPES = {b"NPC_", b"RACE", b"ARMO", b"ARMA", b"LVLN", b"KYWD", b"SPEL", b"MGEF", b"CSTY"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def release_pins(out):
    path = out / "release-pins.json"
    pins = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else dict(plugins={}, additional_sources=[])
    for source in pins.get("additional_sources", []):
        actual = hashlib.sha256((ROOT / source["path"]).read_bytes()).hexdigest()
        if actual != source["sha256"]:
            raise RuntimeError("Approved source snapshot changed: " + source["path"])
    return pins


def decode(raw, plugin, masters):
    row = inventory.decode_record(raw, plugin, masters)
    record = Record(raw)
    def resolve(value):
        if not value:
            return None
        slot = value >> 24
        owner = masters[slot] if slot < len(masters) - 1 else masters[-1]
        return f"{owner.casefold()}:{value & 0xffffff:06x}"
    row["ATKR"] = [resolve(inventory.u32(value)) for tag, value in record.subs if tag == b"ATKR" and len(value) == 4]
    row["keywords"] = [resolve(inventory.u32(value[offset:])) for tag, value in record.subs if tag == b"KWDA"
                       for offset in range(0, len(value), 4)]
    attacks, pending = [], None
    for tag, value in record.subs:
        if tag == b"ATKD":
            if len(value) != 44:
                raise ValueError(f"{row['id']}: expected 44-byte ATKD, got {len(value)}")
            pending = [value[:8].hex(), resolve(inventory.u32(value[8:])), value[12:28].hex(),
                       resolve(inventory.u32(value[28:])), value[32:].hex()]
        elif tag == b"ATKE":
            if pending is None:
                raise ValueError(f"{row['id']}: ATKE has no ATKD")
            attacks.append(dict(event=value.rstrip(b"\0").decode("cp1252"), data=pending))
            pending = None
    if pending is not None:
        raise ValueError(f"{row['id']}: ATKD has no ATKE")
    row["attack_data"] = sorted(attacks, key=lambda item: json.dumps(item, sort_keys=True))
    return row


def read_records(data, approved_hashes):
    table, vanilla_skeletons, vanilla_projects = {}, set(), set()
    accepted_changes, snapshots = [], []
    for plugin in data["plugins"]:
        name = Path(plugin["path"]).name
        expected = approved_hashes.get(name.casefold(), plugin["sha256"])
        attempted = []
        for path in (ROOT / "lanes/flat/Game/Data" / name, ROOT / plugin["path"]):
            if not path.is_file():
                continue
            raw = path.read_bytes()
            actual = hashlib.sha256(raw).hexdigest()
            attempted.append(dict(path=str(path), sha256=actual))
            if actual == expected:
                break
        else:
            raise RuntimeError("No hash-matched snapshot for " + name + ": " + json.dumps(attempted))
        snapshots.append(dict(plugin=name, path=path.relative_to(ROOT).as_posix(), sha256=actual))
        changed = actual != plugin["sha256"]
        if changed:
            accepted_changes.append(dict(path=path.relative_to(ROOT).as_posix(), inventory_sha256=plugin["sha256"], release_sha256=actual,
                                         reason="Explicitly approved release snapshot; case signatures are read from these bytes"))
        header = Record(next(inventory.walk(raw))[1])
        masters = [value.rstrip(b"\0").decode("cp1252") for tag, value in header.subs if tag == b"MAST"] + [path.name]
        for tag, record, _, _ in inventory.walk(raw):
            if tag not in TYPES:
                continue
            row = decode(record, plugin, masters)
            table[row["id"]] = row
            if path.name.casefold() in BASE_MASTERS and tag == b"RACE":
                vanilla_skeletons.update(row["skeletons"])
                vanilla_projects.update(row["projects"])
    vanilla_behaviors = set()
    data_dir = ROOT / "lanes/flat/Game/Data"
    for path in data_dir.glob("*.bsa"):
        if not path.name.casefold().startswith(("skyrim - ", "dawnguard", "dragonborn", "hearthfires")):
            continue
        reader = inventory.BsaReader(path)
        try:
            vanilla_behaviors.update(name.replace("\\", "/").casefold() for name in reader.files if name.casefold().endswith(".hkx"))
        finally:
            reader.close()
    return table, vanilla_skeletons, vanilla_projects, vanilla_behaviors, accepted_changes, snapshots


def body_signature(key, monster, table):
    sources = inventory.inherit(key, "id", 1, table)
    model_fields = {"MOD3" if table[source]["actor_flags"] & 1 else "MOD2" for source in sources}
    direct = {asset["path"] for source in sources for asset in table[source]["assets"]
              if asset["path"].endswith(".nif")}
    skins = inventory.inherit(key, "WNAM", 1, table)
    if not skins:
        skins = [skin for race in monster["races"] for skin in table[race].get("WNAM", [])]
    armature = sorted({arma for skin in skins for arma in table[skin].get("armature", [])})
    models = sorted(direct | {asset["path"] for arma in armature for asset in table[arma]["assets"]
                              if asset["field"] in model_fields and asset["path"].endswith(".nif")})
    return dict(models=models, body_armature=armature)


def case_signature(monster, table):
    key = monster["id"]
    attack = inventory.inherit(key, "attack_data", 0x800, table)
    attack_races = inventory.inherit(key, "ATKR", 0x800, table) or monster["races"]
    if not attack:
        attack = [item for race in attack_races for item in table[race]["attack_data"]]
    return dict(races=sorted(monster["races"]), skeletons=sorted(monster["skeletons"]),
                body=body_signature(key, monster, table), attacks=attack,
                spells=sorted(monster["spells"], key=lambda item: item["id"]))


def build(data, table, vanilla_skeletons, vanilla_projects, vanilla_behaviors):
    groups, excluded = {}, []
    for monster in data["monsters"]:
        key = monster["id"]
        if key.rsplit(":", 1)[0] in BASE_MASTERS:
            excluded.append(dict(base=key, reason="Override of a vanilla or DLC base"))
            continue
        humanoid = bool(monster["skeletons"]) and all(path.startswith(HUMANOID_PREFIX) for path in monster["skeletons"])
        custom_race = bool(monster["races"]) and any(race.rsplit(":", 1)[0] not in BASE_MASTERS for race in monster["races"])
        if humanoid and not custom_race:
            excluded.append(dict(base=key, reason="Humanoid with only vanilla or DLC races"))
            continue
        signature = case_signature(monster, table)
        case_id = digest(signature)
        groups.setdefault(case_id, dict(id=case_id, signature=signature, members=[]))["members"].append(key)
    lookup = {monster["id"]: monster for monster in data["monsters"]}
    cases = []
    for case in groups.values():
        members = sorted(case["members"])
        representative = min(members, key=lambda key: (-len(lookup[key]["static_failures"]), key))
        creature = lookup[representative]
        custom_skeletons = sorted(set(creature["skeletons"]) - vanilla_skeletons)
        custom_graphs = sorted(set(creature["behavior_graphs"]) - vanilla_behaviors)
        custom_behavior = bool(custom_graphs) or any(project not in vanilla_projects for project in creature["animation_projects"])
        humanoid = bool(creature["skeletons"]) and all(path.startswith(HUMANOID_PREFIX) for path in creature["skeletons"])
        case.update(representative=representative, members=members, custom_race_humanoid=humanoid,
                    risk=dict(custom_skeletons=custom_skeletons, custom_behavior=custom_behavior,
                              custom_graphs=custom_graphs, behavior_graphs=creature["behavior_graphs"]),
                    member_records=[dict(base=key, name=lookup[key]["name"], edid=lookup[key]["edid"],
                                         winning_plugin=lookup[key]["provider_plugin"]) for key in members])
        cases.append(case)
    cases.sort(key=lambda case: (case["custom_race_humanoid"],
                                 not bool(case["risk"]["custom_skeletons"] or case["risk"]["custom_behavior"]),
                                 not bool(case["risk"]["custom_skeletons"]), case["representative"]))
    result = dict(schema=1, source_fingerprint=data["fingerprint"],
                  policy=dict(additions="Canonical FormID owner is not a vanilla or DLC master",
                              humanoids="All mod-added custom-race humanoids, after non-humanoid creatures",
                              deduplication="race, skeleton, model/body ARMA, attack data, declared spells and abilities",
                              order="Non-humanoids first; custom skeleton or behavior first within each group"),
                  inventory_bases=len(data["monsters"]), eligible_bases=sum(len(case["members"]) for case in cases),
                  case_count=len(cases), excluded=excluded, cases=cases)
    result["fingerprint"] = digest(result)
    return result


def tiers(data, variants, metadata):
    import monster_spell_coverage
    lookup = {monster["id"]: monster for monster in data["monsters"]}
    groups = {}
    for variant in variants["cases"]:
        key = dict(skeletons=variant["signature"]["skeletons"], behavior_graphs=variant["risk"]["behavior_graphs"])
        groups.setdefault(digest(key), dict(id=digest(key), signature=key, variants=[]))["variants"].append(variant)
    ordered = sorted(groups.values(), key=lambda group: (
        all(item["custom_race_humanoid"] for item in group["variants"]),
        not any(item["risk"]["custom_skeletons"] or item["risk"]["custom_behavior"] for item in group["variants"]),
        group["id"]))
    assigned, selected = set(), []
    for group in ordered:
        def targets(variant):
            return ({"race:" + race for race in variant["signature"]["races"]}
                    | {"model:" + model for model in variant["signature"]["body"]["models"]}
                    | {"spell:" + spell["id"] for spell in variant["signature"]["spells"] if metadata.get(spell["id"], {}).get("custom")})
        chosen = min(group["variants"], key=lambda variant: (
            -len(targets(variant) - assigned), len(lookup[variant["representative"]]["static_failures"]), variant["representative"]))
        assigned.update(targets(chosen))
        members = sorted({base for variant in group["variants"] for base in variant["members"]})
        selected.append(dict(id=group["id"], signature=group["signature"], representative=chosen["representative"],
            members=members, risk=chosen["risk"], custom_race_humanoid=all(item["custom_race_humanoid"] for item in group["variants"]),
            selected_races=chosen["signature"]["races"], selected_models=chosen["signature"]["body"]["models"],
            available_races=sorted({race for item in group["variants"] for race in item["signature"]["races"]}),
            available_models=sorted({model for item in group["variants"] for model in item["signature"]["body"]["models"]}),
            member_records=[record for item in group["variants"] for record in item["member_records"]]))
    coverage = monster_spell_coverage.assign_coverage(data, metadata, selected)
    casters = {}
    for target in coverage["tier2_targets"]:
        casters.setdefault(target["caster"], []).append(target["spell"])
    tier2 = [dict(id="casts-" + digest(dict(caster=caster, spells=sorted(spells))),
                  representative=caster, members=[caster], cast_targets=sorted(spells))
             for caster, spells in sorted(casters.items())]
    plan = {key: value for key, value in variants.items() if key not in ("cases", "fingerprint", "estimate")}
    plan.update(schema=2, variant_fingerprint=variants["fingerprint"], cases=selected, case_count=len(selected),
                tier2_cases=tier2, tier2_spell_count=len(coverage["tier2_targets"]),
                spell_metadata=metadata, spell_coverage=coverage,
                policy=dict(variants["policy"], deduplication="Skeleton set and behavior-graph set",
                            representative="Greedy coverage of unassigned races, body models and custom spells",
                            body_coverage="Offline NIF, texture and skin-bone audit; only undecidable profiles need extra live cases"))
    plan["fingerprint"] = digest(plan)
    return plan


def select(data, plan, tier=1, *, out=None):
    if plan["source_fingerprint"] != data["fingerprint"]:
        raise RuntimeError("Case plan does not match the pinned inventory")
    lookup = {monster["id"]: monster for monster in data["monsters"]}
    body_review = None
    if tier == 3:
        body_review = json.loads((out / "body-audit/live-cases.json").read_text(encoding="utf-8"))
        selected = [dict(case, id=case["profile_id"]) for case in body_review["cases"]]
    else:
        selected = plan["cases"] if tier == 1 else plan["tier2_cases"]
    monsters = []
    for case in selected:
        base = lookup[case["representative"]]
        target_ids = (set(plan["spell_coverage"]["tier1_targets"].get(base["id"], [])) if tier == 1
                      else set(case["cast_targets"]) if tier == 2 else set())
        spells = []
        for entry in base["spells"]:
            meta = plan.get("spell_metadata", {}).get(entry["id"], {})
            overlay = {}
            if entry["id"] in target_ids:
                overlay["cast_wait_seconds"] = meta["wait_seconds"]
            cast_type = (meta.get("spit") or {}).get("cast_type")
            if cast_type is not None:
                overlay["cast_type"] = cast_type
            spells.append(dict(entry, cast_target=entry["id"] in target_ids, **overlay))
        monsters.append(dict(base, spells=spells, case_id=case["id"], represented_bases=case["members"],
                             coverage_only=tier == 2, body_review_only=tier == 3))
    return dict(data, monsters=monsters, case_plan=plan, active_tier=tier, body_review=body_review,
                phase_input_fingerprint=digest(body_review) if body_review is not None else plan["fingerprint"],
                selection="Tier 1 tests skeleton/behavior groups. Body profiles are audited offline; tier 3 renders only undecidable profiles. Tier 2 tests uncovered custom-effect spells.")


def estimate(plan, out):
    control = json.loads((out / "control-progress.json").read_text(encoding="utf-8"))
    if any(result["status"] != "pass" for result in control["results"].values()):
        raise RuntimeError("Flat-time estimate requires the passing mechanical control")
    folder = Path(next(iter(control["results"].values()))["evidence"])
    observations = [json.loads(line) for line in (folder / "runtime.jsonl").read_text(encoding="utf-8").splitlines()]
    elapsed = (datetime.fromisoformat(observations[-1]["at"]) - datetime.fromisoformat(observations[0]["at"])).total_seconds()
    seconds_per_case = elapsed / len(control["results"])
    tier1_casts = [plan["spell_metadata"][spell]["wait_seconds"] for spells in plan["spell_coverage"]["tier1_targets"].values() for spell in spells]
    tier2_casts = [target["wait_seconds"] for target in plan["spell_coverage"]["tier2_targets"]]
    return dict(kind="Inferred planning estimate, not a measured added-creature runtime",
                source=str(folder / "runtime.jsonl"), control_cases=len(control["results"]),
                control_batch_seconds=elapsed, baseline_seconds_per_case=seconds_per_case,
                tier1_cases=plan["case_count"], tier1_baseline_hours=plan["case_count"] * seconds_per_case / 3600,
                tier1_cast_targets=len(tier1_casts), tier1_cast_budget_hours=sum(tier1_casts) / 3600,
                tier1_hours=(plan["case_count"] * seconds_per_case + sum(tier1_casts)) / 3600,
                tier2_cast_targets=len(tier2_casts), tier2_caster_cases=len(plan["tier2_cases"]),
                tier2_hours=(len(plan["tier2_cases"]) * 15 + sum(tier2_casts)) / 3600,
                assumptions="Tier 2 adds an unmeasured 15 seconds per caster for spawn, staging and frame capture.",
                excludes="Cold starts, extra scripts/loot, crashes and isolation; cast budgets are real cast times plus the declared margin")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=inventory.OUT)
    args = parser.parse_args()
    data = json.loads((args.out / "inventory.json").read_text(encoding="utf-8"))
    frozen = args.out / "coverage-variants.json"
    if frozen.is_file():
        variants = json.loads(frozen.read_text(encoding="utf-8"))
        if variants["source_fingerprint"] != data["fingerprint"]:
            raise RuntimeError("Frozen coverage variants do not match the inventory")
    else:
        pins = release_pins(args.out)
        approvals = {name: value["sha256"] for name, value in pins["plugins"].items()}
        table, skeletons, projects, behaviors, accepted_changes, snapshots = read_records(data, approvals)
        variants = build(data, table, skeletons, projects, behaviors)
        variants.update(accepted_release_changes=accepted_changes, input_snapshots=snapshots,
                        additional_source_pins=pins.get("additional_sources", []))
        variants["fingerprint"] = digest({key: value for key, value in variants.items() if key != "fingerprint"})
        inventory.save(frozen, variants)
    import monster_spell_coverage
    metadata = monster_spell_coverage.analyze_spells(data, args.out)
    plan = tiers(data, variants, metadata)
    plan["fingerprint"] = digest({key: value for key, value in plan.items() if key != "fingerprint"})
    plan["estimate"] = estimate(plan, args.out)
    inventory.save(args.out / "cases.json", plan)
    print(json.dumps({key: plan[key] for key in ("inventory_bases", "eligible_bases", "case_count", "fingerprint", "estimate")}), flush=True)


if __name__ == "__main__":
    main()
