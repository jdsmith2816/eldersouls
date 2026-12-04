"""Audit each approved fixed field against every later active plugin without editing the lane."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT / "tools/fix"))
sys.path.insert(0, str(ROOT / "tools/recreate/death"))
from esp_edit import Plugin, Record
from groupb import providers
from paths import MO2
from scan.inventory import vmad
from merge_definition import load, save, source_keys


def identity(plugin, fid, name):
    if not fid:
        return None
    return f"{(plugin.masters + [name])[fid >> 24]}:{fid & 0xFFFFFF:06X}"


def indexed(path):
    plugin = Plugin(path)
    return plugin, {identity(plugin, record.fid, path.name): record for record in plugin.records()}


def header(path):
    with path.open("rb") as stream:
        start = stream.read(24)
        record = Record(start + stream.read(struct.unpack_from("<I", start, 4)[0]))
    return [data.rstrip(b"\0").decode("cp1252") for tag, data in record.subs if tag == b"MAST"]


def field_value(record, plugin, name, field, offset):
    tag = field.split(".", 1)[0].encode()
    data = record.get(tag)
    if field == "VMAD.script":
        return sorted(script["name"] for script in vmad(data, lambda fid: identity(plugin, fid, name))) if data else []
    if field == "VMAD.ogbm_PetActorScript.Sacrifice":
        return any(prop["name"].casefold() == "sacrifice"
                   for script in vmad(data, lambda fid: identity(plugin, fid, name))
                   if script["name"].casefold() == "ogbm_petactorscript"
                   for prop in script["properties"]) if data else False
    if field.startswith("DATA."):
        return identity(plugin, struct.unpack_from("<I", data, offset)[0], name) if data else None
    if field == "BNAM":
        return struct.unpack_from("<H", data, 4)[0] if data else None
    return [value.rstrip(b"\0").decode("cp1252") for key, value in record.subs if key == tag]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=MO2)
    parser.add_argument("--changes", type=Path, default=ROOT / ".scratch/monsters-fix/build/records.json")
    parser.add_argument("--fixed-plugin", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/monsters-fix/merge")
    parser.add_argument("--staged", action="store_true",
                        help="read the build's staged source edits and fixes input in place of their lane merge inputs")
    args = parser.parse_args()
    staged = {}
    if args.staged:
        work = args.changes.parent
        staged = {(args.lane / row["target"]).resolve(): ROOT / row["source"] for row in load(work / "install-plan.json")}
        fixes = "mods/Elder Souls - Monsters Fixes/optional/Monsters Merged - Fixes.esp"
        staged[(args.lane / fixes).resolve()] = work / "dist/optional/Monsters Merged - Fixes.esp"
    paths = providers(args.lane)
    positions = {path.name: index for index, path in enumerate(paths)}
    chosen = {path.name: path for path in paths}
    fixed_plugin, fixed = indexed(args.fixed_plugin)
    changes = [row for row in load(args.changes)["changes"] if row["record"].endswith(":Monsters Merged.esp")]
    if not changes:
        raise ValueError("The change manifest contains no Monsters Merged records")
    subjects = {row["record"].split(":", 1)[1] for row in changes}
    originals = {name: indexed(chosen[name]) for name in subjects}
    baseline = load(HERE / "merge-identities.json")["merges"]["Monsters Merged"]
    source_for = {target: source for source, target in source_keys(baseline["map"], baseline["fidCache"]).items()}
    rows = []
    for change in changes:
        local, owner = change["record"].split(":", 1)
        key = f"{owner}:{int(local, 16):06X}"
        plugin, records = originals[owner]
        original = records[key]
        field = change["field"]
        offset = None
        if field.startswith("DATA."):
            fid = {"DATA.ImpactData": 0x276, "DATA.PerkToApply": 0x10D969}[field]
            needle = struct.pack("<I", fid)
            data = original.get(b"DATA")
            offsets = [index for index in range(0, len(data) - 3, 4) if data[index:index + 4] == needle]
            if len(offsets) != 1:
                raise ValueError(f"Ambiguous reviewed link offset: {key} {field}: {offsets}")
            offset = offsets[0]
        before = field_value(original, plugin, owner, field, offset)
        after = field_value(fixed[key], fixed_plugin, args.fixed_plugin.name, field, offset)
        if before == after:
            raise ValueError(f"The supplied fixed artifact does not change {key} {field}")
        rows.append({"record": key, "source": source_for.get(f"{int(local, 16):06X}") if owner == "Monsters Merged.esp" else key,
                     "type": original.type, "editorId": original.text(b"EDID"), "field": field,
                     "byteOffset": offset, "before": before, "fixed": after, "later": []})
    by_key = {row["record"]: row for row in rows}
    scanned, headers = [], []
    for index, path in enumerate(paths):
        if index <= min(positions[name] for name in subjects):
            continue
        masters = header(path)
        relevant = {name for name in subjects if name in masters and index > positions[name]}
        headers.append({"plugin": path.name, "masters": masters, "relevantOwners": sorted(relevant)})
        if not relevant:
            continue
        plugin, records = indexed(path)
        scanned.append({"plugin": path.name, "path": path.relative_to(ROOT).as_posix(),
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        for key in records.keys() & by_key.keys():
            row = by_key[key]
            if key.split(":", 1)[0] not in relevant:
                continue
            value = field_value(records[key], plugin, path.name, row["field"], row["byteOffset"])
            status = "old" if value == row["before"] else "fixed" if value == row["fixed"] else "different"
            if status == "fixed":
                action = "Keep the already fixed field and the plugin's unrelated edits."
            elif path.name in {"Synthesis.esp", "Occlusion.esp", "DynDOLOD.esp"}:
                action = "Rerun the generator after source and merge repairs; verify this field in its new output."
            else:
                action = "Thread only the fixed field into this plugin; preserve all unrelated edits."
            row["later"].append({"plugin": path.name, "loadOrderIndex": index, "value": value,
                                  "status": status, "action": action})
    definition = next(item for item in load(HERE / "merge-definition.json")["merges"]
                      if item["name"] == "Monsters Merged")
    source_positions = {item["filename"]: index for index, item in enumerate(definition["plugins"])}
    source_rows = {row["source"]: row for row in rows if row["record"].startswith("Monsters Merged.esp:")}
    source_owners = {key.split(":", 1)[0] for key in source_rows}
    internal, absent_inputs = [], []
    for index, entry in enumerate(definition["plugins"]):
        path = staged.get((args.lane / entry["sourcePath"]).resolve(), args.lane / entry["sourcePath"])
        if not path.is_file():
            absent_inputs.append(entry["sourcePath"])
            continue
        relevant = {owner for owner in header(path) if owner in source_owners and index > source_positions[owner]}
        if not relevant:
            continue
        plugin, records = indexed(path)
        for key in records.keys() & source_rows.keys():
            row = source_rows[key]
            if key.split(":", 1)[0] not in relevant:
                continue
            value = field_value(records[key], plugin, path.name, row["field"], row["byteOffset"])
            status = "old" if value == row["before"] else "fixed" if value == row["fixed"] else "different"
            internal.append({"source": key, "mergedRecord": row["record"], "plugin": entry["filename"],
                             "path": entry["sourcePath"], "field": row["field"], "value": value,
                             "fixed": row["fixed"], "status": status,
                             "action": "Carry the fixed field into this later merge input; preserve unrelated edits."
                             if status != "fixed" else "Keep this already fixed merge-input override."})
    report = {"profile": "1. Elder Souls", "staged": args.staged, "changes": len(rows),
              "mergedChanges": sum(row["record"].startswith("Monsters Merged.esp:") for row in rows),
              "intentionalExceptions": [], "scannedLaterPlugins": scanned, "laterPluginHeaders": headers,
              "mergeInputOverrides": internal, "absentMergeInputs": absent_inputs, "records": rows}
    save(args.out / "downstream.json", report)
    lines = ["# Downstream fixed-field audit", "", "Every approved record appears below, including records with no later override.",
             "The audit covers merge-owned fixes. FormIDs are canonical local identities, not runtime load-order IDs.",
             "", "Only the named fixed field is compared. An old field in a later record hides that fix even when the plugin changes another field.",
             "No differing fixed-field value is automatically treated as intentional. Preserve unrelated Synthesis race and actor changes.",
             "", "| Merged record | Source identity | Field | Later copies, in load order |", "| --- | --- | --- | --- |"]
    for row in rows:
        later = "; ".join(f"{item['plugin']} ({item['status']})" for item in row["later"]) or "None"
        lines.append(f"| {row['record']} | {row['source']} | {row['field']} | {later} |")
    lines += ["", "## Threading decisions", ""]
    for row in rows:
        for item in row["later"]:
            lines.append(f"- `{row['record']}` `{row['field']}` in `{item['plugin']}`. {item['action']}")
    lines += ["", "## Overrides inside the merge inputs", ""]
    for item in internal:
        lines.append(f"- `{item['source']}` `{item['field']}` in `{item['plugin']}` is `{item['status']}`. {item['action']}")
    if absent_inputs:
        lines += ["", "The following configured merge inputs are not installed yet. Their contents were not audited."]
        lines += [f"- `{path}`" for path in absent_inputs]
    lines += ["", "All later active plugin headers were inspected. A plugin without the owning merge as a master cannot override these fixed identities.",
              "The broad merge-override totals in the original review include other records; they do not imply conflicts with this fixed-record set."]
    lines += ["", "No approved fixed-field override was identified as an intentional exception. This does not authorize replacing unrelated record fields.",
              "", "`downstream.json` includes the compared old, fixed, and later values, the actual providers, and their hashes.",
              "The audit reads the selected release profile" + (" with the staged merge inputs in place of their lane copies." if args.staged else ".")
              + " It does not launch MO2, Skyrim, or any generator.", ""]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "downstream.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{report['mergedChanges']} merge-owned fixes; {len(rows)} total fixed rows; "
          f"{sum(len(row['later']) for row in rows)} later overriding copies")


if __name__ == "__main__":
    main()
