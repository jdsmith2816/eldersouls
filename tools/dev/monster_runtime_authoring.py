"""Attach base-authored lifecycle and body-model evidence to live cases."""
import hashlib
import json
from pathlib import Path

import monster_cases as cases
import monster_inventory as inventory


def attach(data, out):
    coverage_path = out / "coverage-variants.json"
    if not coverage_path.is_file():
        return data
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    pins = cases.release_pins(out)
    body_path = out / "body-audit/results.json"
    body_bytes = body_path.read_bytes() if body_path.is_file() else b""
    key = cases.digest(dict(inventory=data["fingerprint"], coverage=coverage["fingerprint"], pins=pins,
                            audit=hashlib.sha256(body_bytes).hexdigest(),
                            source=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                            parser=hashlib.sha256(Path(cases.__file__).read_bytes()).hexdigest()))
    cache_path = out / "runtime-authoring.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    if cache.get("fingerprint") != key:
        table, *_ = cases.read_records(data, {name: value["sha256"] for name, value in pins["plugins"].items()})
        models = {base: variant["signature"]["body"]["models"]
                  for variant in coverage["cases"] for base in variant["members"]}
        loads = {}
        if body_bytes:
            for profile in json.loads(body_bytes)["profiles"]:
                for load in profile["loads"]:
                    for base in load["bases"]:
                        loads[base] = dict(profile=profile["id"], status=load["status"])
        ghost_keywords = {identity for identity, value in table.items() if value.get("type") == "KYWD"
                          and (value.get("edid") or "").casefold() in {"actortypeghost", "ghost", "nocorpse"}}
        metadata = {}
        for base, record in table.items():
            if record.get("type") != "NPC_":
                continue
            flags = inventory.inherit(base, "actor_flags", 0x80, table) or [record["actor_flags"]]
            reasons = []
            if all(value & (1 << 14) for value in flags):
                reasons.append("NPC ACBS Summonable flag")
            if all(value & (1 << 29) for value in flags):
                reasons.append("NPC ACBS IsGhost flag")
            if any(script["name"].casefold() == "defaultghostscript" for script in record["scripts"]):
                reasons.append("NPC defaultGhostScript binding")
            keyword_sources = inventory.inherit(base, "id", 0x1000, table)
            races = inventory.inherit(base, "race", 1, table)
            if (keyword_sources and all(ghost_keywords.intersection(table[source]["keywords"]) for source in keyword_sources)
                    or races and all(ghost_keywords.intersection(table[race]["keywords"]) for race in races)):
                reasons.append("NPC or race ghost/no-corpse keyword")
            for script in record["scripts"]:
                for prop in script.get("properties", []):
                    if prop.get("value") is True and prop["name"].casefold() in {
                            "bnocorpse", "nocorpse", "bremovecorpse", "removecorpse", "dissolveondeath", "disintegrateondeath"}:
                        reasons.append("NPC script boolean " + script["name"] + "." + prop["name"])
            metadata[base] = dict(body_models=models.get(base, []), body_audit=loads.get(base),
                                  lifecycle=dict(may_dissolve=bool(reasons), reasons=reasons, actor_flags=flags,
                                                 no_activation=all(value & (1 << 23) for value in flags)))
        cache = dict(fingerprint=key, source=dict(coverage=coverage["fingerprint"], pins=pins), bases=metadata)
        inventory.save(cache_path, cache)
    monsters = []
    for monster in data["monsters"]:
        enriched = dict(monster, **cache["bases"].get(monster["id"], {}))
        body = enriched.get("body_audit") or {}
        if body.get("status") == "fail":
            enriched["static_failures"] = [*monster["static_failures"],
                "Offline body audit failed for profile " + body["profile"] + "; see body-audit/results.json"]
        monsters.append(enriched)
    return dict(data, monsters=monsters)
