"""Attach base-authored lifecycle and body-model evidence to live cases."""
import hashlib
import json
from pathlib import Path

import monster_cases as cases
import monster_inventory as inventory

def conjure_reasons(spell_ids, table):
    reasons = []
    for spell_id in spell_ids:
        for effect in (table.get(spell_id) or {}).get("EFID") or []:
            for script in (table.get(effect) or {}).get("scripts") or []:
                if script["name"].casefold() == "rom_da15_randomeffect_script":
                    reasons.append("Effect script ROM_DA15_RandomEffect_Script deletes the conjure")
                for prop in script.get("properties") or []:
                    if prop.get("name", "").casefold() == "rom_spelltype" and str(prop.get("value", "")).casefold() == "conjureab":
                        reasons.append("Effect property ROM_SpellType is ConjureAb")
    return list(dict.fromkeys(reasons))


def annotate_spells(monster, table):
    style = (table.get(monster["id"]) or {}).get("combat_style")
    magic = (table.get(style) or {}).get("magic_score") if style else None
    spells = []
    for entry in monster.get("spells") or []:
        record = table.get(entry["id"]) or {}
        expect, reason = True, None
        if entry.get("kind") != "SHOU" and entry.get("type") == 0 and magic == 0:
            expect, reason = False, "Combat style scores magic at 0"
        spells.append(dict(entry, equip_type=record.get("equip_type"), expect_cast=expect, expect_cast_reason=reason))
    return spells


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
        removed = {name for name, value in pins["plugins"].items() if value.get("removed")}
        approvals = {name: value["sha256"] for name, value in pins["plugins"].items() if value.get("sha256")}
        readable = [plugin for plugin in data["plugins"] if Path(plugin["path"]).name.casefold() not in removed]
        table, *_ = cases.read_records(dict(data, plugins=readable), approvals)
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
            spell_ids = [spell["id"] for spell in next((monster.get("spells") or [] for monster in data["monsters"] if monster["id"] == base), [])]
            spell_ids = spell_ids or record.get("SPLO") or []
            reasons.extend(conjure_reasons(spell_ids, table))
            style = record.get("combat_style")
            metadata[base] = dict(body_models=models.get(base, []), body_audit=loads.get(base),
                                  magic_score=(table.get(style) or {}).get("magic_score") if style else None,
                                  spell_equip={spell_id: (table.get(spell_id) or {}).get("equip_type") for spell_id in spell_ids},
                                  lifecycle=dict(may_dissolve=bool(reasons), reasons=reasons, actor_flags=flags,
                                                 no_activation=all(value & (1 << 23) for value in flags)))
        cache = dict(fingerprint=key, source=dict(coverage=coverage["fingerprint"], pins=pins), bases=metadata)
        inventory.save(cache_path, cache)
    monsters = []
    for monster in data["monsters"]:
        enriched = dict(monster, **cache["bases"].get(monster["id"], {}))
        magic = enriched.get("magic_score")
        equip = enriched.get("spell_equip") or {}
        spells = []
        for entry in enriched.get("spells") or []:
            expect, reason = True, None
            if entry.get("kind") != "SHOU" and entry.get("type") == 0 and magic == 0:
                expect, reason = False, "Combat style scores magic at 0"
            spells.append(dict(entry, equip_type=equip.get(entry["id"], entry.get("equip_type")),
                               expect_cast=expect, expect_cast_reason=reason))
        enriched["spells"] = spells
        body = enriched.get("body_audit") or {}
        if body.get("status") == "fail":
            enriched["static_failures"] = [*monster["static_failures"],
                "Offline body audit failed for profile " + body["profile"] + "; see body-audit/results.json"]
        monsters.append(enriched)
    return dict(data, monsters=monsters)
