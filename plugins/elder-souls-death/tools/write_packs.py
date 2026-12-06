"""Write per-mod realm packs from the policy and the slot table.

The native plugin loads Data/SKSE/Plugins/ElderSoulsDeath/*.json. Domain index is the slot in
tools/recreate/death/domain_slots.json. Gate rows come from build_entries.py, or from the packs
already on disk when only the policy changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = Path(__file__).resolve().parents[1]
POLICY = ROOT / "tools/recreate/death/realm_policy.json"
SLOTS = ROOT / "tools/recreate/death/domain_slots.json"
PACKS = PLUGIN / "packs"
GUARD = ROOT / "tools/recreate/death/guard_policy.json"
IGNORED = ROOT / "tools/recreate/death/ignored_targets.json"
VANILLA = {"Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"}
FAMILIES = {
    "quest_pitfighter.esp": "pit-fighter",
    "quest_pitfighter_dlc01.esp": "pit-fighter",
    "OCW_Obscure's_CollegeofWinterhold.esp": "college",
}
REQUIRES = {
    "core": ["Skyrim.esm"],
    "pit-fighter": ["quest_pitfighter.esp"],
    "lal": ["Alternate Start - Live Another Life.esp"],
    "college": ["OCW_Obscure's_CollegeofWinterhold.esp"],
}
OPTIONAL = {"pit-fighter": ["quest_pitfighter_dlc01.esp"]}
LAL = "Alternate Start - Live Another Life.esp"
# The controller waits while any of these is active. The second row is LAL's vanilla Helgen start:
# chargen completes at stage 20 before MQ101 puts the player on the cart.
START_GATES = {
    "lal": [
        {"quest": f"{LAL}:000DAF", "until_completed": True},
        {"quest": f"{LAL}:000DAF", "start_stages": [20], "end_quest": "Skyrim.esm:03372B",
         "end_until_completed": True},
    ],
}
STAGE_CONFIRMS = [
    {"trigger": "Vigilant.esm:03B67B", "quest": "Vigilant.esm:038526", "stage": 20, "destination": "Vigilant.esm:036E5D"},
    {"trigger": "Vigilant.esm:4D039F", "quest": "Vigilant.esm:4D0376", "stage": 70, "destination": "Vigilant.esm:081E4C"},
    {"trigger": "Vigilant.esm:442D8C", "quest": "Vigilant.esm:4419E5", "stage": 40, "destination": "Vigilant.esm:081E4C"},
    {"trigger": "Vigilant.esm:4454B8", "quest": "Vigilant.esm:444115", "stage": 40, "destination": "Vigilant.esm:081E4C"},
    {"trigger": "arnima.esm:6BD4E2", "quest": "arnima.esm:3B67E6", "stage": 70, "destination": "arnima.esm:1DD65A"},
    {"quest": "Skyrim.esm:02AC68", "stage": 55, "destination": "Skyrim.esm:085C53"},
]


def plugin_of(form: str) -> str:
    return form.rsplit(":", 1)[0]


def family_of(plugin: str) -> str | None:
    if plugin in VANILLA:
        return None
    return FAMILIES.get(plugin, Path(plugin).stem.lower().replace(" ", "-").replace("_", "-"))


def pack_of(forms: list[str]) -> str:
    families = {family_of(plugin_of(form)) for form in forms} - {None}
    if len(families) > 1:
        raise ValueError(f"A row spans more than one mod family: {sorted(families)} {forms}")
    return families.pop() if families else "core"
def slot_index(domains: list[dict]) -> dict[str, int]:
    if not SLOTS.is_file():
        raise FileNotFoundError("tools/recreate/death/domain_slots.json is the domain index; it is missing")
    sys.path.insert(0, str(ROOT / "tools/recreate/death"))
    from domain_slots import load, slot_of
    entries = load()["domains"]
    return {domain["key"]: slot_of(entries, domain["key"]) for domain in domains}




def gates_from_bindings(bindings: dict) -> list[dict]:
    rows = []
    for trigger, binding in sorted(bindings.items()):
        row = {
            "trigger": trigger,
            "destination": binding["destination"],
            "kind": binding["kind"],
            "prospective": binding["prospective"],
            "first_stage": binding.get("first_stage", 0),
            "end_stage": binding.get("end_stage", 0),
            "intercept": binding.get("intercept", True),
        }
        if "quest" in binding:
            row["quest"] = binding["quest"]
        rows.append(row)
    return rows


def gates_on_disk() -> list[dict]:
    rows = []
    if PACKS.is_dir():
        for path in sorted(PACKS.glob("*.json")):
            rows.extend(json.loads(path.read_text(encoding="utf-8")).get("gates", []))
    return rows



def documents(policy: dict, gates: list[dict]) -> dict[str, dict]:
    domains = policy["domains"]
    slots = slot_index(domains)
    packs: dict[str, dict] = {}

    def pack(name: str) -> dict:
        if name not in packs:
            packs[name] = {
                "schema": 1, "id": name, "requires": [], "optional": OPTIONAL.get(name, []),
                "domains": [], "gates": [], "flag_allowlist": [], "recovery_owners": [], "unsafe_cells": [],
            }
        return packs[name]

    for index, domain in enumerate(domains):
        forms = [*domain["worlds"], *domain["locations"], *domain["cells"]]
        pack(pack_of(forms))["domains"].append({
            "key": domain["key"],
            "index": slots[domain["key"]],
            "priority": domain["priority"],
            "classification": domain["classification"],
            "quest_owned": domain["quest_owned"],
            "owner_quest": domain["owner_quest"],
            "owner_alias": domain["owner_alias"],
            "allow_after_release": domain["allow_after_release"],
            "windows": [{
                "quest": window["quest"],
                "start_stages": list(window["start_stages"]),
                "end_quest": window["end_quest"],
                "ends": list(window["ends"]),
                "residence_release": window["residence_release"],
                "require_running": window["require_running"],
                "door": window["door"],
            } for window in domain["windows"]],
            "worlds": list(domain["worlds"]),
            "locations": list(domain["locations"]),
            "cells": list(domain["cells"]),
        })
        if slots[domain["key"]] != index and not SLOTS.is_file():
            raise ValueError(f"Slot fallback disagrees with list position for {domain['key']}")
    owner_slots = json.loads(SLOTS.read_text(encoding="utf-8"))["recovery_owners"]
    owners = {row["key"]: row for row in policy.get("recovery_owners", [])}
    for slot, key in enumerate(owner_slots):
        if not isinstance(key, str):
            continue
        owner = owners[key]
        pack(pack_of([owner["quest"]]))["recovery_owners"].append({
            "key": key, "index": slot, "quest": owner["quest"], "alias": owner["alias"],
        })
    for cell in json.loads(GUARD.read_text(encoding="utf-8"))["cells"]:
        pack(pack_of([cell["id"]]))["unsafe_cells"].append(cell["id"])
    for form in json.loads(IGNORED.read_text(encoding="utf-8"))["forms"]:
        pack(pack_of([form["id"]])).setdefault("ignored_targets", []).append(form["id"])
    for world in policy["flag_allowlist"]:
        pack(pack_of([world]))["flag_allowlist"].append(world)
    for gate in gates:
        forms = [gate["trigger"], gate["destination"], *([gate["quest"]] if "quest" in gate else [])]
        pack(pack_of(forms))["gates"].append(gate)
    for name, rows in START_GATES.items():
        pack(name)["start_gates"] = rows
    for row in STAGE_CONFIRMS:
        forms = [row["quest"], row["destination"], *([row["trigger"]] if "trigger" in row else [])]
        pack(pack_of(forms)).setdefault("stage_confirms", []).append(row)
    pack("new-beginnings")["requires"] = [LAL, "Alternate Start - Live Another Life - New Beginnings.esp"]
    from build_script_overrides import script_pack
    from entry_metadata import load_metadata
    scripts = json.loads((PLUGIN / "scripts/patches/manifest.json").read_text(encoding="utf-8"))["scripts"]
    scripts += load_metadata(PLUGIN)["scripts"]
    for script in scripts:
        pack(script_pack(script["winning_pex"])).setdefault("scripts", []).append({
            "pex": script["output"],
            "upstream_pex_sha256": script["winning_pex_sha256"],
            "patch_sha256": hashlib.sha256((PLUGIN / script["patch"]).read_bytes()).hexdigest(),
        })
    for name, document in packs.items():
        document["requires"] = document["requires"] or (["Skyrim.esm"] if name == "core" else REQUIRES.get(name) or _requires(name, document))
        document["domains"].sort(key=lambda row: row["index"])
        document["gates"].sort(key=lambda row: row["trigger"])
        document["flag_allowlist"].sort()
        document["recovery_owners"].sort(key=lambda row: row["index"])
        document["unsafe_cells"].sort()
        if "ignored_targets" in document:
            document["ignored_targets"] = sorted(set(document["ignored_targets"]))
    return dict(sorted(packs.items()))


def _requires(name: str, document: dict) -> list[str]:
    plugins = set()
    for domain in document["domains"]:
        plugins.update(plugin_of(form) for form in [*domain["worlds"], *domain["locations"], *domain["cells"]])
    for gate in document["gates"]:
        plugins.update(plugin_of(form) for form in (gate["trigger"], gate["destination"], gate.get("quest")) if form)
    for row in document.get("stage_confirms", []):
        plugins.update(plugin_of(form) for form in (row["quest"], row["destination"], row.get("trigger")) if form)
    plugins.update(plugin_of(form) for form in document["flag_allowlist"])
    plugins.update(plugin_of(form) for form in document.get("unsafe_cells", []))
    plugins.update(plugin_of(form) for form in document.get("ignored_targets", []))
    plugins.update(plugin_of(owner["quest"]) for owner in document.get("recovery_owners", []))
    plugins -= VANILLA
    plugins -= set(document["optional"])
    if len(plugins) != 1:
        raise ValueError(f"Pack {name} requires {sorted(plugins) or 'no plugin'}")
    return sorted(plugins)



def expand(packs: dict[str, dict]) -> tuple[list[tuple[int, str, str]], list[str], list[str]]:
    domains = [domain for document in packs.values() for domain in document["domains"]]
    seen = set()
    ordered = []
    for domain in sorted(domains, key=lambda row: (-row["priority"], row["index"])):
        if domain["key"] in seen:
            raise ValueError(f"Duplicate domain key {domain['key']}")
        seen.add(domain["key"])
        ordered.append(domain)
    forms = []
    for domain in ordered:
        for kind, field in (("World", "worlds"), ("Location", "locations"), ("Cell", "cells")):
            forms.extend((domain["index"], kind, form) for form in domain[field])
    width = max(domain["index"] for domain in ordered) + 1
    keys = [""] * width
    for domain in ordered:
        keys[domain["index"]] = domain["key"]
    allow = sorted(form for document in packs.values() for form in document["flag_allowlist"])
    return forms, keys, allow



def write(packs: dict[str, dict]) -> None:
    PACKS.mkdir(exist_ok=True)
    wanted = {f"{name}.json" for name in packs}
    for path in PACKS.glob("*.json"):
        if path.name not in wanted:
            path.unlink()
    for name, document in packs.items():
        (PACKS / f"{name}.json").write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def build(policy_path: Path = POLICY) -> dict[str, dict]:
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    return documents(policy, gates_on_disk())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, default=POLICY)
    args = parser.parse_args()
    packs = build(args.policy)
    write(packs)
    forms, keys, _ = expand(packs)
    print(f"Wrote {len(packs)} packs, {len(forms)} domain forms, {sum(1 for key in keys if key)} domains")


if __name__ == "__main__":
    main()
