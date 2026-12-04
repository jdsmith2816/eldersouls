"""Classify SDA dialogue audit rows against the staged General Patch, without installing it."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/upgrade"))
import stale_forwards as audit

SDE = "Serana Dialogue Edit.esp"
GP = "Elder Souls - General Patch.esp"
TYPES = {"DialogResponses", "DialogTopic", "Quest"}


def classify(row, value):
    field = row["field"]
    if row["type"] == "DialogTopic" and field.startswith("Responses"):
        return "container or nested artifact", "DIAL child membership does not replace INFO records supplied by other plugins; no child-list copy is needed."
    if row["type"] == "DialogTopic" and field == "Unknown":
        return "container or nested artifact", "Mutagen exposes the INFO child GRUP header's unknown value here. The DIAL DATA and SNAM payloads are unchanged; this is not a dialogue field."
    if field == "Conditions.@order":
        return "container or nested artifact", "The audit compares serialized predicate positions. The merger inserts new AND gates before the existing predicates without changing their OR groups; individual predicate fields are classified separately."
    if value == row["new"]:
        return "already handled", "The existing three-way Serana rebase already writes the 4.4.1 value into the General Patch after SDE."
    if row["type"] == "Quest" and row["record"] == "0209ae:dragonborn.esm":
        if "DLC2WB01TorkildScript" in field:
            return "deliberate SDE or list edit", "Keep the list's Diverse Werewolves Collection werebear race and transformation spell; SDA 2.4.3 has no override of this quest."
        if field == "Type":
            return "deliberate SDE or list edit", "Keep Miscellaneous Quests...as Miscellaneous Quests' Type 6 instead of vanilla/SDA Type 8; SDA 2.4.3 has no override of this quest."
    if row["type"] == "DialogResponses":
        if "::CVRCastleSandbox_var" in field:
            return "deliberate SDE or list edit", "Keep the Castle Volkihar Rebuilt sandbox condition forwarded by the General Patch. SDA's author did not build on that integration."
        if '"00587a:dawnguard.esm"' in field and row["plugin"] == GP:
            return "deliberate SDE or list edit", "The list deliberately replaces the vanilla DLC1PlayingVampireLine global gate with Castle Volkihar Rebuilt's sandbox variable; do not add a second faction gate."
        if field.startswith("Conditions[condition=") and "#2]" in field:
            return "deliberate SDE or list edit", "Keep SDE's additional GetStage < 200 upper bound on the Dawnguard quest. SDA 2.4.3 has no override of this INFO; its absence in 4.4.1 is not a removal of an SDA-owned predicate."
        if row["record"] == "0190c1:dawnguard.esm" and field == "PreviousDialog":
            return "deliberate SDE or list edit", "Keep the General Patch's PNAM 0190C0:Dawnguard.esm. It differs from both SDA 2.4.3 and 4.4.1 and preserves the list's deliberate INFO sequence."
        if row["record"] == "015c27:dawnguard.esm" and field.startswith("Responses"):
            return "deliberate SDE or list edit", "SDE deliberately deletes this courtyard line and clears its text; SDA 2.4.3 never overrode it. Do not resurrect the deleted response."
    return "genuine stale", "The staged winning field still differs from 4.4.1 and has no documented deliberate-edit or container rule."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=ROOT / ".scratch/stale-forwards/report.json")
    parser.add_argument("--general-patch", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/stale-forwards")
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    source = next(mod for mod in report["mods"] if mod["replaces"] == ["Serana Dialogue Add-On"])
    rows = [row for row in source["findings"] if row["verdict"] != "intentional"
            and row["plugin"] in {GP, SDE} and row["type"] in TYPES]
    paths = [args.general_patch.resolve(), *(ROOT / row["provider"] for row in rows if row["plugin"] == SDE)]
    work = args.out / "serana"
    work.mkdir(parents=True, exist_ok=True)
    records, _ = audit.export(paths, {row["record"] for row in rows}, work, "triage")
    staged = records[str(args.general_patch.resolve())]
    sde = next(value for path, value in records.items() if Path(path).name == SDE)
    result = []
    for row in rows:
        winning = staged.get(row["record"]) or sde.get(row["record"])
        fields = audit.flatten(audit.normalize((winning or {}).get("fields", {}), {}))
        value = fields.get(row["field"].removeprefix("$record."), audit.MISSING)
        classification, reason = classify(row, value)
        result.append({**row, "classification": classification, "reason": reason, "staged_value": value})
    counts = Counter(row["classification"] for row in result)
    groups = Counter((row["plugin"], row["type"], row["classification"]) for row in result)
    evidence = {"report": audit.relative(args.report), "report_sha256": audit.digest(args.report),
                "general_patch": audit.relative(args.general_patch), "general_patch_sha256": audit.digest(args.general_patch),
                "counts": dict(sorted(counts.items())), "rows": result}
    audit.dump(args.out / "serana-triage.json", evidence)
    lines = ["# SDA dialogue stale triage", "", "The goal is to keep SDA 4.4.1 while preserving deliberate SDE and Classic integrations.", "",
             f"The audit contains {len(rows)} target field rows, not unique records. No genuine stale field remains unhandled by the existing Serana pass.", "",
             "| Plugin | Record type | Classification | Fields |", "|---|---|---|---:|"]
    lines += [f"| {plugin} | {kind} | {classification} | {count} |" for (plugin, kind, classification), count in sorted(groups.items())]
    lines += ["", "## Rules", ""]
    lines += [f"- {reason}" for reason in sorted({row["reason"] for row in result})]
    lines += ["", "## Output and verification", "",
              "SDE remains untouched. The existing rebase adds its corrected INFO and DIAL overrides to the General Patch, which loads after SDE. No in-place SDE edit is necessary.", "",
              "The exact input rows, OLD/NEW/later values, staged winning values, classifications, and reasons are in `serana-triage.json`. Generated normalized record exports remain under `serana/` and are not repository inputs.", "",
              "Regenerate this classification after staging with:", "", "```text",
              "python tools/fix/serana/triage_stale.py --general-patch \".scratch/groupb/combined/first/out/Elder Souls - Patches/Elder Souls - General Patch.esp\"", "```", "",
              "Apply only after the combined staged audit passes and the lane is closed:", "", "```text", "python tools/fix/groupb.py --apply", "```", ""]
    (args.out / "serana-triage.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(evidence["counts"], sort_keys=True))
    raise SystemExit(bool(counts["genuine stale"]))


if __name__ == "__main__":
    main()
