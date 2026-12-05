"""Build native entry bindings and the curator's capture list from the gate audit."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from entry_metadata import classify_entry, load_metadata, write_coverage

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = Path(__file__).resolve().parents[1]
PLAYER = {"game.getplayer()", "::playerref_var", "akactionref", "akactivatedby", "activator1", "whodid"}
sys.path.insert(0, str(ROOT / "tools" / "recreate" / "death"))
from domain_slots import load as load_slots
SHADERS = {"door": "Skyrim.esm:03B6CB GhostFXShader", "portal": "Skyrim.esm:01C858 WardFXShader",
           "book": "Skyrim.esm:064D67 GhostEtherealFXShader", "precursor": "Skyrim.esm:054223 SoulTrapTargetActFXS"}


def form_spec(key: str) -> str:
    plugin, local = key.rsplit(":", 1)
    return f'{{ "{plugin}", 0x{local} }}'


def domain_header(policy: Path) -> str:
    """Realm domain spatial tests in slot order, the domain keys, and the WRLD-flag allow-list."""
    data = json.loads(policy.read_text(encoding="utf-8"))
    table = load_slots()
    by_key = {domain["key"]: domain for domain in data["domains"]}
    indexed = [(slot, by_key[entry]) for slot, entry in enumerate(table["domains"])
               if isinstance(entry, str) and entry in by_key]
    missing = [domain["key"] for domain in data["domains"] if domain["key"] not in {domain["key"] for _slot, domain in indexed}]
    if missing:
        raise ValueError(f"Domain has no slot: {missing[0]}")
    ordered = sorted(indexed, key=lambda item: (-item[1]["priority"], item[0]))
    lines = ["#pragma once", "", "inline constexpr DomainForm kDomainForms[]{"]
    for slot, domain in ordered:
        for field, kind in (("worlds", "World"), ("locations", "Location"), ("cells", "Cell")):
            lines += [f"\t{{ {slot}, DomainFormKind::{kind}, {form_spec(key)} }}," for key in domain[field]]
    lines += ["};", "", "inline constexpr const char* kDomainKeys[]{"]
    for entry in table["domains"]:
        key = entry if isinstance(entry, str) and entry in by_key else ""
        lines.append(f'\t"{key}",')
    lines += ["};", "", "inline constexpr FormSpec kFlagAllowlist[]{"]
    lines += [f"\t{form_spec(key)}," for key in data["flag_allowlist"]]
    return "\n".join(lines + ["};", ""])


def write_domain_header(policy: Path) -> None:
    (PLUGIN / "src/RealmDomains.h").write_text(domain_header(policy), encoding="utf-8")


def build(inventory: Path, policy: Path):
    references = json.loads((inventory / "references.json").read_text())
    cache = json.loads((inventory / "scan-cache.json").read_text())
    transitions = json.loads((inventory / "transitions.json").read_text())
    domains = json.loads(policy.read_text())["domains"]
    metadata = load_metadata(PLUGIN)
    domains.sort(key=lambda value: -value["priority"])
    for precursor in metadata["precursors"]:
        metadata["tests"].append({
            "id": "P-" + precursor["trigger"],
            "entry": precursor["trigger"] + " to " + precursor["destination"],
            "steps": "Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture."
        })
    records = cache["records"]
    attachments = {**cache["attachments"], **json.loads((inventory / "extra-attachments.json").read_text())}
    spatial = {}
    for key, cell in records.items():
        if cell["type"] != "CELL":
            continue
        locations = set()
        location = cell.get("XLCN")
        while location and location not in locations:
            locations.add(location)
            location = records.get(location, {}).get("PNAM")
        spatial[key] = [d["key"] for d in domains if key in d["cells"] or
                        cell.get("world") in d["worlds"] or locations.intersection(d["locations"])]

    def candidates(reference):
        ref = references.get(reference, {})
        return spatial.get(ref.get("cell"), []) or [d["key"] for d in domains if ref.get("world") in d["worlds"]]

    def domain(reference):
        return next(iter(candidates(reference)), None)

    def is_player(value):
        if isinstance(value, dict):
            if value.get("alias", -1) < 0:
                return value.get("form") == "Skyrim.esm:000014"
            aliases = records.get(value.get("form"), {}).get("aliases", [])
            return any(a["index"] == value["alias"] and a.get("ALFR") == "Skyrim.esm:000014" for a in aliases)
        return str(value).lower() in PLAYER

    targets = defaultdict(set)
    evidence = defaultdict(set)
    for row in transitions:
        args = row["args"]
        if (row["record"] and row["function"].lower() == "onactivate" and row["method"].lower() == "moveto"
                and is_player(row["object"]) and args and isinstance(args[0], dict)
                and args[0].get("alias", -1) == -1):
            targets[row["record"]].add(args[0]["form"])
            evidence[row["record"]].add(row["script"])
    bindings = {key: {"destination": next(iter(value)), "prospective": False, "kind": "portal"}
                for key, value in targets.items() if len(value) == 1 and domain(next(iter(value)))}
    for key, attachment in attachments.items():
        for script in attachment.get("scripts", []):
            if script["name"].lower() != "dlc2blackbookscript":
                continue
            marker = next((p["value"].get("form") for p in script["properties"]
                           if p["name"].lower() == "dungeonmarker" and isinstance(p["value"], dict)), None)
            if marker and domain(marker):
                bindings[key] = {"destination": marker, "prospective": True, "kind": "book"}
                evidence[key].add(script["name"])
    for precursor in [*json.loads((PLUGIN / "entry-precursors.json").read_text())["entries"], *metadata["precursors"]]:
        key = precursor["trigger"]
        bindings[key] = {**precursor, "prospective": True}
        evidence[key].add(precursor["evidence"])
    scripted = []
    for row in transitions:
        if row["method"].lower() != "moveto" or not is_player(row["object"]) or not row["args"]:
            continue
        raw_target = row["args"][0]
        marker = raw_target.get("form") if isinstance(raw_target, dict) else None
        if marker and raw_target.get("alias", -1) >= 0:
            alias = next((a for a in records.get(marker, {}).get("aliases", [])
                          if a["index"] == raw_target["alias"]), {})
            marker = alias.get("ALFR")
            if not marker and alias.get("ALUA"):
                placed = [key for key, ref in references.items() if ref.get("base") == alias["ALUA"]]
                marker = placed[0] if len(placed) == 1 else None
        key = domain(marker)
        if not key and row["script"].lower() == "dlc2bookdungeoncontrollerscript" and row["function"].lower() == "moveplayertodungeon":
            key = "apocrypha"
        if not key and row["script"].lower() in ("tos_arenaquestscript", "tos_dlc_arenaquestscript"):
            key = "pit-fighter-arenas"
        if not key:
            continue
        covered = ((row["record"] in bindings and bindings[row["record"]].get("intercept", True) and row["function"].lower() == "onactivate") or
                   (key == "azuras-star" and row["script"].lower().startswith("qf_da01_")) or
                   (key == "pelagius-mind" and row["script"].lower().startswith("qf_da15_")) or
                   (key == "vaermina-torpor" and marker == "Skyrim.esm:09DDE1") or
                   (key == "apocrypha" and row["function"].lower() == "moveplayertodungeon"))
        reason = "Native player activation or the reviewed owning-script precursor confirms before this entry."
        if not covered:
            function = row["function"].lower()
            if function == "onactivate":
                reason = "The owning script selects among destinations; no unique cancellable activation target is established."
            elif function == "ontriggerenter":
                reason = "A trigger-volume move bypasses the player activation call; no owning-script override is supplied."
            elif function == "onequipped":
                reason = "An equipment handler owns this move; cancelling its partially executed handler would change equipment state."
            elif function in ("ondying", "ondeath"):
                reason = "This is a forced death/quest transition, not a player activation."
            else:
                reason = "A quest/scene handler owns this move; no cancellable player-input precursor is verified."
        entry = {"script": row["script"], "function": row["function"], "source_record": row["record"],
                 "destination": marker, "domain": key, "domains": candidates(marker) or [key], "stage": row.get("stage"),
                 "status": "pre-entry" if covered else "unresolved",
                 "reason": reason, "precursors": row.get("player_triggered_precursors", {})}
        scripted.append(classify_entry(entry, metadata["coverage"]))
    rows = []
    for key, door in cache["doors"].items():
        target = door.get("target")
        if target and domain(target) and domain(key) != domain(target):
            rows.append({"reference": key, "destination": target, "domain": domain(target), "kind": "door", "source": "XTEL"})
    for key, binding in bindings.items():
        placed = [key] if key in references else [k for k, r in references.items() if r.get("base") == key]
        for reference in placed:
            if binding["prospective"] or domain(reference) != domain(binding["destination"]):
                rows.append({"reference": reference, "destination": binding["destination"],
                             "domain": domain(binding["destination"]), "kind": binding["kind"],
                             "source": ", ".join(sorted(evidence[key]))})
    unique = {}
    for row in rows:
        key = (row["reference"], row["destination"])
        if key in unique:
            row["source"] = unique[key]["source"] + "; " + row["source"]
        unique[key] = row
    rows = list(unique.values())
    rows.sort(key=lambda r: (r["domain"], r["reference"]))
    for index, row in enumerate(rows, 1):
        row["capture"] = f"E{index:04}"
        row["shader"] = SHADERS[row["kind"]]
        ref = references.get(row["reference"], {})
        row["cell"] = ref.get("cell")
        row["initially_disabled"] = bool(ref.get("flags", 0) & 0x800)

    form = form_spec

    header = ["#pragma once", "", "inline constexpr GateBinding kGateBindings[]{"]
    for key, binding in sorted(bindings.items()):
        quest = form(binding["quest"]) if "quest" in binding else "{}"
        condition = (f', {quest}, {binding.get("first_stage", 0)}, {binding.get("end_stage", 0)}, '
                     f'{str(binding.get("intercept", True)).lower()}, ShaderKind::{binding["kind"].title()}')
        header.append(f'\t{{ {form(key)}, {form(binding["destination"])}, {str(binding["prospective"]).lower()}{condition} }},')
    header += ["};", ""]
    (PLUGIN / "src/EntryBindings.h").write_text("\n".join(header), encoding="utf-8")
    write_domain_header(policy)
    report = {"schema_version": 1, "shader_review": "Candidate defaults. All four require in-game comparison before curator approval.",
              "shader_candidates": list(SHADERS.values()), "entries": rows,
              "scripted_entries": scripted,
              "ambiguous_activation_targets": {k: sorted(v) for k, v in sorted(targets.items()) if len(v) != 1}}
    (PLUGIN / "entry-review.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lines = ["# Guarded entry capture list", "", report["shader_review"], "",
             "Each row is a static candidate, not permission to enable a disabled or debug reference. Enter through its owning quest.",
             "For each row, capture all four candidates using `SetEntryShaderCandidate`, then restore candidate -1 and capture the type default.",
             "Record the capture ID, reference, chosen shader, and any per-object exception. Confirm cancellation before continuing the quest.", "",
             "| Capture | Reference | Destination | Domain | Type default | Evidence |", "|---|---|---|---|---|---|"]
    for row in rows:
        lines.append(f'| {row["capture"]} | `{row["reference"]}` | `{row["destination"]}` | {row["domain"]} | `{row["shader"]}` | {row["source"]} |')
    lines += ["", "## Owning-script test cases", "",
              "For every case, start from an unwarned save. Record the script pin, quest stage, player inventory, and trigger state before and after cancellation.", "",
              "| Test | Entry | Steps |", "|---|---|---|"]
    for test in metadata["tests"]:
        lines.append(f'| {test["id"]} | {test["entry"]} | {test["steps"]} |')
    (PLUGIN / "entry-captures.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    readme_path = PLUGIN / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    begin, end = "<!-- BEGIN GENERATED ENTRY TESTS -->", "<!-- END GENERATED ENTRY TESTS -->"
    before, region = readme.split(begin, 1)
    _, after = region.split(end, 1)
    tests = ["| Test | Entry | Steps |", "|---|---|---|"]
    tests.extend(f'| {test["id"]} | {test["entry"]} | {test["steps"]} |' for test in metadata["tests"])
    readme_path.write_text(before + begin + "\n" + "\n".join(tests) + "\n" + end + after, encoding="utf-8")
    write_coverage(PLUGIN, domains, rows, scripted, metadata, candidates)
    lines = ["# Scripted guarded entry inventory", "",
             "These are direct player MoveTo calls into known guarded domains. The audit's local caller chains are evidence, not proof of every possible player precursor.",
             "The table includes return/internal moves when the source cannot be statically placed. It does not claim that every row is a new domain entry.", "",
             "| Script and function | Source binding | Destination | Domain | Handling | Reason |",
             "|---|---|---|---|---|---|"]
    for row in scripted:
        lines.append(f'| `{row["script"]}.{row["function"]}` | `{row["source_record"]}` | `{row["destination"]}` | {row["domain"]} | {row["status"]} | {row["reason"]} |')
    (PLUGIN / "entry-scripted.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Built {len(bindings)} entry bindings and {len(rows)} capture rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=ROOT / ".scratch/death-audit")
    parser.add_argument("--policy", type=Path, default=ROOT / "tools/recreate/death/realm_policy.json")
    parser.add_argument("--domains-only", action="store_true", help="regenerate only src/RealmDomains.h")
    args = parser.parse_args()
    if args.domains_only:
        write_domain_header(args.policy)
    else:
        build(args.inventory, args.policy)
