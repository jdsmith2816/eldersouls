"""Classify the preserved stale-forward report and compare a staged audit without changing a lane."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLASSES = {
    "independent": ("Independent later edits", "The later field differs from OLD, NEW and the effective base. This is not evidence of approval or of a stale forward."),
    "container": ("Additive child-record containers", "CELL Persistent/Temporary, WRLD SubCells/SubCellsUnknown and DIAL Responses contain separately loaded records. A later plugin omitting a child does not delete the earlier child. Do not copy these arrays."),
    "navigation": ("Navigation metadata", "NAVI MapInfos and PreferredPathing use plugin-local indexed structures. A matching old index is not proof of an old navmesh. Navmesh regeneration owns reconciliation; do not copy individual indices."),
    "path-case": ("Case-only asset paths", "Windows and Skyrim resolve these cubemap paths without case sensitivity. OLD and NEW name the same file. No plugin edit is needed."),
    "rom-classic": ("RoM Classic mechanics", "The RoM pass restores the original mechanical record set and fields. The pristine archive's redesigned Dragon Priest effect is not the Classic target. Keep the original ISC override."),
    "beast-classic": ("BeastHHBB non-face fields", "BeastRebuild CopyFace explicitly excludes packages, level, health, perks, template and height. Its verification rejects every non-face NPC change. Keep the Classic mechanics, including the original height."),
    "beast-face": ("Shadowed BeastHHBB face links", "These earlier NPC copies lack new source headparts, but the rebuilt NPC merge and winning Synthesis use remapped merged headparts. Do not add an active override of a merge or rewrite losing third-party NPC copies."),
    "music-classic": ("Classic soundtrack selection", "The Soulmancer pass changes only removed 2.0 track links to the same-song successors. Other track selection, ducking, flags and cell music remain Classic. The audit compares pristine upstream playlists, not the approved list selection."),
    "sda-rom": ("Explicit RoM Classic override of SDA", "RoM's Classic pass deliberately restores the Dawnbreaker effects. Its explicit list override takes precedence over SDA's vampire immunity and script changes under the accepted Classic mechanics policy. No new curator choice is required."),
    "sda-water": ("Shadowed SDA water metadata", "All six intermediate water-height differences lose later. The actual current winners are Synthesis for 0cab92:skyrim.esm with height 0, and Occlusion for 01a27a:skyrim.esm with height 3.4028235e38. Both equal NEW. No plugin edit or curator choice is needed."),
    "sda-integration": ("SDA dialogue and quest integration", "Group B's Serana rebase owns winning General Patch INFO, DIAL and QUST data. Preserve independent list edits and take accepted SDA changes where they are not intentional overrides. Earlier SDE records can remain different when the General Patch wins."),
    "sda-handled": ("SDA changes already forwarded", "The staged winning General Patch field equals accepted SDA 4.4.1. Historical SDE overrides remain earlier in load order. The existing Serana rebase is the proper owner; no in-place SDE or merge edit is needed."),
    "sda-artifact": ("SDA comparison artifacts", "Dialogue child GRUP metadata and condition-array serialization order are not independent gameplay changes. Predicate values and OR groups are checked separately."),
    "sda-deliberate": ("Deliberate SDA integrations", "Keep the existing Castle Volkihar Rebuilt sandbox predicate instead of its contradictory vanilla gate, SDE quest-stage limits and deleted courtyard line, the list INFO sequence, Diverse Werewolves bindings and Miscellaneous Quests type."),
    "wintersun-classic": ("Wintersun DA10 list integration", "The author's current Wintersun patch removes its DA10 override. That removal does not delete the General Patch's explicit quest integration. Keep its existing alias flags and expanded stage-80 journal text; the Serana pass reconciles its VMAD with the winning script."),
}


def identity(row):
    return tuple(row[name] for name in ("mod", "plugin", "record", "field"))


def classify(row):
    if row["verdict"] == "intentional":
        return "independent"
    kind, field = row["type"], row["field"]
    if ((kind == "Cell" and field.startswith(("Persistent", "Temporary")))
            or (kind == "Worldspace" and field.startswith(("SubCells", "SubCellsUnknown")))
            or (kind == "DialogTopic" and field.startswith("Responses"))):
        return "container"
    if kind == "NavigationMeshInfoMap":
        return "navigation"
    if field == "WaterEnvironmentMap" and isinstance(row["old"], str) and isinstance(row["new"], str):
        if row["old"].replace("/", "\\").casefold() == row["new"].replace("/", "\\").casefold():
            return "path-case"
    mod = row["mod"]
    if mod.startswith("Reliquary of Myth") and kind == "MagicEffect":
        return "rom-classic"
    if mod.startswith("Beast Hair") and kind == "Npc":
        return "beast-face" if field.startswith("HeadParts") else "beast-classic"
    if mod.startswith("Soulmancer") and (kind == "MusicType" or field == "Music"):
        return "music-classic"
    if mod.startswith("Serana Dialogue Add-On"):
        if kind == "MagicEffect" and row["plugin"] == "Reliquary of Myth.esp":
            return "sda-rom"
        if kind == "Cell" and field == "WaterHeight":
            return "sda-water"
        if kind in {"DialogResponses", "DialogTopic", "Quest"}:
            return "sda-integration"
    if mod.startswith("Wintersun - Serana") and kind == "Quest":
        return "wintersun-classic"
    raise ValueError(f"Unclassified finding: {identity(row)}")


def rows(report):
    return [{"mod": mod["mod"], **row} for mod in report["mods"] for row in mod["findings"]]


def cell(value):
    return str(value).replace("|", "&#124;").replace("\n", " ").replace("`", "&#96;")


def build(baseline, staged=None, serana=None, groupb=None):
    initial = rows(baseline)
    remaining = {identity(row): row for row in rows(staged)} if staged else None
    sda_proof = {(row["plugin"], row["record"], row["field"]): row for row in (serana or {}).get("rows", [])}
    proof_classes = {"already handled": "sda-handled", "container or nested artifact": "sda-artifact",
                     "deliberate SDE or list edit": "sda-deliberate"}
    counts, groups = Counter(), Counter()
    details = []
    for row in initial:
        category = classify(row)
        proof = sda_proof.get((row["plugin"], row["record"], row["field"])) if row["mod"].startswith("Serana Dialogue Add-On") else None
        if proof is not None:
            category = proof_classes[proof["classification"]]
        counts[category] += 1
        if category == "independent":
            continue
        groups[(row["mod"], row["plugin"], row["type"], category)] += 1
        detail = {**row, "class": category}
        if proof is not None:
            detail.update(reason=proof["reason"], staged_value=proof["staged_value"])
        if remaining is not None:
            candidate = remaining.get(identity(row))
            detail["staged_verdict"] = candidate["verdict"] if candidate else None
            detail["staged_later"] = candidate["later"] if candidate else None
        details.append(detail)
    if sum(counts.values()) != len(initial):
        raise AssertionError("Triage does not cover every input finding")
    if groupb and (groupb["newReferenceProblems"] or groupb["combinedReferenceProblems"] != 202):
        raise ValueError("Staged references differ from the accepted 202-problem baseline")
    return {"baseline_counts": baseline["counts"], "total_findings": len(initial),
            "class_counts": dict(counts), "staged_counts": staged["counts"] if staged else None,
            "groupb": groupb,
            "groups": [{"mod": mod, "plugin": plugin, "type": kind, "class": category, "count": count}
                       for (mod, plugin, kind, category), count in sorted(groups.items())],
            "findings": details}

def provenance(plugin):
    if plugin in {"Elder Souls - General Patch.esp", "Synthesis.esp"}:
        return "Group B-threaded output"
    if "merged" in plugin.casefold():
        return "Merge source copy"
    if plugin in {"DynDOLOD.esp", "Occlusion.esp"}:
        return "Generated output"
    return "Third-party override with historical field evidence"



def render(result):
    lines = ["# Classic stale-forward triage", "",
             "Goal: classify every original finding, stage unambiguous repairs through their owners, and retain only genuine curator decisions.", "",
             "Counts are field findings, not distinct records or bugs. The preserved baseline includes every intermediate override, even when it loses later.",
             "The machine-readable `triage.json` retains every non-independent finding with OLD, NEW, later, record, field and disposition.", "",
             "## Rules", "",
             "- General Patch and Synthesis are rebuilt by ordered Group B passes. A historical downstream match does not prove that their current output was authored against OLD.",
             "- A third-party compatibility patch retains its independent edits. A merge repair belongs to an inactive source-FormID fixes plugin and must be mirrored through map.json, never a separate active override of the merge.",
             "- RoM, Soulmancer and BeastHHBB have Classic-preservation passes. Their explicit ownership masks take precedence over pristine NEW mechanics.",
             "- SDA 4.4.1 is accepted in full. NEW wins unless the list deliberately overrides it. Distinguish dialogue/quest behavior from additive record groups and incidental cell data.",
             "- Cosmetic differences are not automatically safe to copy. Asset identity and the winning provider matter. No generator is rerun in this task.", "",
             "## Coverage", "", f"All {result['total_findings']:,} baseline fields are assigned exactly one class.", "",
             "| Class | Fields | Disposition |", "|---|---:|---|"]
    for key, count in sorted(result["class_counts"].items()):
        title, rule = CLASSES[key]
        lines.append(f"| {title} | {count:,} | {rule} |")
    lines += ["", "## Later plugin and record type", "",
              "Independent edits are counted above but omitted from this reverting-field table.", "",
              "| Upgrade | Later plugin | Record type | Provenance | Class | Fields |", "|---|---|---|---|---|---:|"]
    for group in result["groups"]:
        lines.append("| " + " | ".join(cell(value) for value in (group["mod"], group["plugin"], group["type"],
                     provenance(group["plugin"]), CLASSES[group["class"]][0], group["count"])) + " |")
    lines += ["", "## Curator decisions", "",
              "No new mechanics choice or compatibility field-copy patch is required. The existing Classic passes and Serana rebase cover the intentional and unambiguous cases.", "",
              "### Navigation metadata", "", CLASSES["navigation"][1], ""]
    members = [row for row in result["findings"] if row["class"] == "navigation"]
    by_record = defaultdict(list)
    for row in members:
        by_record[(row["record"], row.get("edid"))].append(row)
    for (record, edid), findings in sorted(by_record.items(), key=lambda item: item[0][0]):
        lines.append(f"- `{record}` ({edid or 'no EditorID'}), {len(findings)} fields across {len({row['plugin'] for row in findings})} later plugins.")
        example = findings[0]
        lines.append(f"  Example `{cell(example['field'])}`. OLD `{json.dumps(example['old'])}`; NEW `{json.dumps(example['new'])}`; later `{json.dumps(example['later'])}`.")
        lines.append("  Fields: `MapInfos[...]` and/or `PreferredPathing.NavmeshTree[...]`. Exact values for every row are in triage.json. Recommendation: reconcile with final navmesh generation, not a field-copy patch.")
    lines += ["", "DynDOLOD, Occlusion and Synthesis generation are not run here. Their eventual runs must use the final repaired load order.", ""]
    if result["staged_counts"] is not None:
        lines += ["", "## Staged audit", "", "Raw staged audit counts: `" + json.dumps(result["staged_counts"], sort_keys=True) + "`.",
                  "A vanished field can be a corrected comparison artifact, a newly intentional value, or a repair. It is not by itself proof of a plugin repair."]
    if result["groupb"] is not None:
        verification = result["groupb"]
        lines += ["", "## Verification", "",
                  f"Group B staged {len(verification['outputs'])} files. Its second pass is byte-identical: `{verification['rerunByteIdentical']}`.",
                  f"Typed-reference problems remain {verification['combinedReferenceProblems']}; new problems: {len(verification['newReferenceProblems'])}. The existing 202 are not introduced by this task.",
                  "No additional fixes plugin is justified. Rebuilding existing owners avoids changing approved Classic mechanics or writing incorrect source IDs into merges.", "",
                  "## Apply when the instance is free", "",
                  "1. Close MO2, Skyrim and DynDOLOD in Classic. Do not stop another agent's session.",
                  "2. Keep `.scratch/groupb/combined/originals` intact. Run `python tools/fix/groupb.py --apply`.",
                  "3. Run `python tools/upgrade/fixes.py check` and `python tools/check_paths.py`.",
                  "4. Run `python tools/upgrade/stale_forwards.py --out .scratch/stale-forwards/applied` against the installed providers. Keep the original report and staged report for comparison.",
                  "5. Schedule the generator-owned work against the final load order. Do not resolve indexed NAVI differences by copying fields.", "",
                  "Regenerate this document with `python tools/upgrade/triage_stale.py --staged .scratch/stale-forwards/staged/report.json --serana .scratch/stale-forwards/serana-triage.json --groupb-report .scratch/groupb/combined/report.json`."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / ".scratch/stale-forwards/report.json")
    parser.add_argument("--staged", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/stale-forwards")
    parser.add_argument("--serana", type=Path, help="Exact row evidence from tools/fix/serana/triage_stale.py.")
    parser.add_argument("--groupb-report", type=Path)
    args = parser.parse_args()
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    staged = json.loads(args.staged.read_text(encoding="utf-8")) if args.staged else None
    serana = json.loads(args.serana.read_text(encoding="utf-8")) if args.serana else None
    groupb = json.loads(args.groupb_report.read_text(encoding="utf-8")) if args.groupb_report else None
    result = build(baseline, staged, serana, groupb)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "triage.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (args.out / "triage.md").write_text(render(result), encoding="utf-8")
    print(json.dumps({"total_findings": result["total_findings"], "class_counts": result["class_counts"]}, sort_keys=True))


if __name__ == "__main__":
    main()
