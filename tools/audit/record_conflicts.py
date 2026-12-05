"""Audit the release's typed record conflicts without writing to either instance.

Run: python tools/audit/record_conflicts.py
Outputs: .scratch/conflict-audit/records.md and records.json.
A finding is an audit candidate, not permission to change another author's mod.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import itertools
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/upgrade"))
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
import stale_forwards as sf
from paths import MO2, ORIGINAL

ABSENT = {"$absent": True}
VANILLA = {name.casefold() for name in sf.BASE_MASTERS}
PRIORITY = {"Quest": 0, "Npc": 1, "Race": 2, "LeveledNpc": 3, "LeveledItem": 3,
            "LeveledSpell": 3, "Spell": 4, "MagicEffect": 4, "Perk": 4,
            "DialogResponses": 5, "Package": 5, "Cell": 98, "Worldspace": 99}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def list_owned(path):
    return path.parent.name.casefold().startswith("elder souls") or "general patch" in path.stem.casefold()


def is_patch(path):
    name = path.stem.casefold()
    return list_owned(path) or "patch" in name or name in {"synthesis", "dyndolod", "occlusion"}


def canonical(fields):
    return canonical_vmad(sf.flatten(sf.normalize(fields, {})))


def canonical_vmad(flat):
    identifiers = {"Name", "ScriptName", "FragmentName", "FileName"}
    for field in [field for field in flat if vmad_field(field)]:
        value = flat.pop(field)
        key = re.sub(r'\[Name=("(?:[^"\\]|\\.)*")',
                     lambda match: "[Name=" + json.dumps(json.loads(match[1]).casefold(), ensure_ascii=False, separators=(",", ":")),
                     field)
        if field.rsplit(".", 1)[-1] in identifiers and isinstance(value, str):
            value = value.casefold()
        flat[key] = value
    return flat


def vmad_field(field):
    return field.startswith("VirtualMachineAdapter.") or field == "VirtualMachineAdapter"


def changes(base, value):
    return {field: (base.get(field, ABSENT), value.get(field, ABSENT))
            for field in sorted(base.keys() | value.keys())
            if base.get(field, ABSENT) != value.get(field, ABSENT)}


def master_closures(headers):
    result = {}
    visiting = set()

    def visit(name):
        if name in result:
            return result[name]
        if name in visiting:
            raise ValueError(f"Cyclic master dependency: {name}")
        visiting.add(name)
        masters = {m.casefold() for m in headers.get(name, {}).get("masters", [])}
        closure = set(masters)
        for master in masters:
            closure.update(visit(master))
        visiting.remove(name)
        result[name] = closure
        return closure

    for name in headers:
        visit(name)
    return result


def record_audit(chain, closures, owned, patches):
    """Consume an ordered record chain and return source-level carry-forward results.

    Each row owns a canonical flat field map. Baselines are winners among the
    source plugin's declared master closure, never the previous unrelated mod.
    Every lost field retains baseline, source and winning values.
    """
    for row in chain:
        row["flat"] = canonical_vmad(row["flat"])
    winner = chain[-1]
    modded = [r for r in chain if r["plugin"].casefold() not in VANILLA]
    if len(modded) < 2:
        return []
    findings = []
    deltas = []
    for source in modded:
        masters = closures.get(source["plugin"].casefold(), set())
        bases = [r for r in chain if r["plugin"].casefold() in masters]
        base = bases[-1]["flat"] if bases else {}
        delta = changes(base, source["flat"])
        deltas.append((source, bool(bases), delta))
        if source is winner:
            continue
        vmad = {field: pair for field, pair in delta.items() if vmad_field(field)}
        lost = loss_rows(vmad, winner["flat"], source["flat"])
        if lost:
            findings.append(finding("vmad", source, winner, lost,
                                    carried=len(vmad) - len(lost), total=len(vmad)))
    if winner["plugin"].casefold() in owned:
        for source, has_base, delta in deltas:
            if source is winner:
                continue
            lost = loss_rows(delta, winner["flat"], source["flat"])
            if lost:
                result = finding("patch_delta", source, winner, lost,
                                 carried=len(delta) - len(lost), total=len(delta))
                result["source_delta"] = "override" if has_base else "creation"
                findings.append(result)
    elif winner["plugin"].casefold() not in patches:
        different = [(s, d) for s, has_base, d in deltas if has_base and d]
        signatures = {json.dumps(d, sort_keys=True) for _, d in different}
        if len(different) >= 2 and len(signatures) >= 2:
            for source, delta in different:
                if source is winner:
                    continue
                lost = loss_rows(delta, winner["flat"], source["flat"])
                if lost:
                    findings.append(finding("plain_conflict", source, winner, lost,
                                            carried=len(delta) - len(lost), total=len(delta)))
    return findings


def condition_groups(flat, prefix):
    order = flat.get(prefix + ".@order")
    if order is None:
        return None
    groups, seen, members = Counter(), Counter(), []
    for identity in order:
        seen[identity] += 1
        suffix = f"#{seen[identity]}" if seen[identity] > 1 else ""
        path = f"{prefix}[{identity}{suffix}]"
        flags = flat.get(path + ".Flags")
        if not isinstance(flags, int) or path + ".CompareOperator" not in flat or path + ".ComparisonValue" not in flat:
            return None
        members.append(json.dumps([identity, flat[path + ".CompareOperator"],
                                   flat[path + ".ComparisonValue"], flags & ~1], sort_keys=True))
        if not flags & 1:
            groups[tuple(sorted(members))] += 1
            members = []
    if members:
        groups[tuple(sorted(members))] += 1
    return groups


def loss_rows(delta, winning, source_fields):
    result, preserved = [], {}
    for field, (base, source) in delta.items():
        value = winning.get(field, ABSENT)
        if value == source:
            continue
        prefix = None
        if field.endswith("Conditions.@order"):
            prefix = field.removesuffix(".@order")
        elif "[condition=" in field:
            candidate, tail = field.rsplit("[condition=", 1)
            leaf = tail.rsplit("].", 1)[-1]
            if leaf in {"Flags", "CompareOperator", "ComparisonValue"} or leaf.startswith("Data."):
                prefix = candidate
        if prefix is not None:
            if prefix not in preserved:
                before, after = condition_groups(source_fields, prefix), condition_groups(winning, prefix)
                preserved[prefix] = before is not None and after is not None and before <= after
            if preserved[prefix]:
                continue
        result.append({"field": field, "base": base, "source": source, "winner": value,
                       "resolution": "revert" if value == base else "blend"})
    return result


def finding(kind, source, winner, lost, carried, total):
    resolutions = Counter(row["resolution"] for row in lost)
    return {"kind": kind, "record": winner["key"], "type": winner["type"], "edid": winner.get("edid"),
            "source": source["plugin"], "winner": winner["plugin"], "lost": lost,
            "carried_fields": carried, "changed_fields": total,
            "resolution": "partial blend" if carried else "revert" if resolutions["blend"] == 0 else "blend",
            "classification": "likely defect", "evidence": [],
            "consequence": consequence(kind, winner["type"], lost),
            "proposal": "Review the named fields against both mod requirements, then carry the needed delta in the existing list patch and add a fix-ledger entry. Do not copy the entire source record."}


def consequence(kind, record_type, lost):
    if kind == "vmad":
        return "[INFERENCE] A missing script, property binding, alias binding or fragment can prevent its event or quest behavior, or run it against a different target."
    return {"Quest": "[INFERENCE] Quest stages, objectives, aliases, conditions or script bindings can differ from the source mod's intended progression.",
            "Npc": "[INFERENCE] Actor appearance, equipment, stats, AI or quest behavior can lose the source mod's change.",
            "Race": "[INFERENCE] Race abilities, actor behavior or appearance can lose the source mod's change.",
            "LeveledItem": "[INFERENCE] Loot entries or their distribution can lose the source mod's change.",
            "LeveledNpc": "[INFERENCE] Encounter actors or their distribution can lose the source mod's change.",
            "MagicEffect": "[INFERENCE] Effect conditions or bindings can change who receives the effect, when it triggers, or its visuals.",
            "DialogResponses": "[INFERENCE] A dialogue line can become available at the wrong quest stage, be reintroduced after deletion, or lose its response or fragment behavior.",
            "DialogTopic": "[INFERENCE] A dialogue topic can lose its intended quest association, priority or branch behavior.",
            "PlacedObject": "[INFERENCE] A placed object's base, position, enable conditions or flags can change, so it can appear in the wrong place or state.",
            "Cell": "[INFERENCE] Scalar cell changes can affect terrain visibility, water height, object culling or maximum-height data. Nested child-record membership is classified separately.",
            "Worldspace": "[INFERENCE] Worldspace height, water or large-reference data can affect terrain LOD or object culling.",
            "MusicType": "[INFERENCE] The selected tracks, playback priority, fade timing or volume can differ from the source mod.",
            "MusicTrack": "[INFERENCE] The music file or playback and loop timing can differ from the source mod.",
            "ArmorAddon": "[INFERENCE] Changed race, body-slot or model fields can cause missing armor, the wrong mesh or clipping.",
            "Location": "[INFERENCE] Location keywords, parent or encounter data can change radiant quest selection or location-dependent services.",
            "Static": "[INFERENCE] Model, bounds or material changes can alter the object's appearance, collision or lighting.",
            "MoveableStatic": "[INFERENCE] Model, bounds or material changes can alter the object's appearance, collision or lighting."}.get(record_type,
            "[INFERENCE] The winning record does not preserve all reported source changes; the affected field determines the player-visible behavior.")


def identity(row):
    return row["record"], row["source"].casefold()


def benign_loss(row, field):
    if row["type"] == "DialogTopic" and field["field"] == "Unknown":
        return True
    metadata = {"Version", "Versioning", "ObjectFormat", "ExtraBindDataVersion"}
    if vmad_field(field["field"]) and field["field"].rsplit(".", 1)[-1] in metadata:
        return True
    child = (row["type"], field["field"]) in {("Cell", "Landscape"), ("Worldspace", "TopCell")}
    if child and any(isinstance(value, dict) and "$record" in value for value in (field["source"], field["winner"])):
        if field["source"] == ABSENT or field["winner"] == ABSENT:
            return True
    subtitle = row["type"] == "DialogResponses" and field["field"].startswith("Responses[") and ".Text[" in field["field"]
    if subtitle and isinstance(field["source"], str) and isinstance(field["winner"], str):
        texts = field["source"], field["winner"]
        if not any(char in text for text in texts for char in "<>[]{}$"):
            return re.findall(r"\w+", texts[0].casefold()) == re.findall(r"\w+", texts[1].casefold())
    return (row["type"] == "Quest" and ".LogEntries[" in field["field"] and ".Entry[" in field["field"] and
            isinstance(field["source"], str) and isinstance(field["winner"], str) and
            field["source"].strip() == field["winner"].strip())


def classify(current, original, decisions=(), history=None):
    historic = defaultdict(set)
    if history is None:
        for row in original:
            historic[identity(row)].update((f["field"], json.dumps(f["source"], sort_keys=True), json.dumps(f["winner"], sort_keys=True)) for f in row["lost"])
    previous_key, previous_chain = None, []
    for row in current:
        row["classification"], row["evidence"] = "likely defect", []
        row["consequence"] = consequence(row["kind"], row["type"], row["lost"])
        if history is not None and previous_key != row["record"]:
            previous_key = row["record"]
            previous_chain = [json.loads(r[0]) for r in history.execute("SELECT payload FROM records WHERE key=? ORDER BY position", (previous_key,))]
            for previous in previous_chain:
                previous["flat"] = canonical_vmad(previous["flat"])
        source = next((r["flat"] for r in previous_chain if r["plugin"].casefold() == row["source"].casefold()), None)
        winning = previous_chain[-1]["flat"] if previous_chain else None
        inherited = []
        for field in row["lost"]:
            if history is not None:
                inherited.append(source is not None and winning is not None and
                                 source.get(field["field"], ABSENT) == field["source"] and
                                 winning.get(field["field"], ABSENT) == field["winner"])
            else:
                inherited.append((field["field"], json.dumps(field["source"], sort_keys=True),
                                  json.dumps(field["winner"], sort_keys=True)) in historic[identity(row)])
        row["baseline"] = "inherited" if all(inherited) else "mixed" if any(inherited) else "new in Classic"
        row["inherited_fields"] = sum(inherited)
        row["new_fields"] = len(inherited) - sum(inherited)
        if all(inherited):
            row["classification"] = "intentional"
            row["evidence"] = ["1.5.3 parity: the same source values are lost to the same effective values in lanes/original. This is parity evidence, not proof that the inherited behavior is desirable."]
        if all(benign_loss(row, f) for f in row["lost"]):
            row["classification"] = "benign"
            row["evidence"] = ["Only VMAD serialization metadata, nested child-record membership, journal edge whitespace, or subtitle punctuation/case differs. Subtitle words and markup must be preserved. Nested LAND/CELL records are independently compared; a missing parent container is not a child deletion."]
            row["consequence"] = "No gameplay change was detected in the reported fields."
        reviewed = False
        for decision in decisions:
            if (decision["record"].casefold() == row["record"] and
                    decision["source"].casefold() == row["source"].casefold() and
                    decision["winner"].casefold() == row["winner"].casefold() and
                    decision["kind"] == row["kind"] and
                    decision["fields"] == {f["field"]: {"source": f["source"], "winner": f["winner"]} for f in row["lost"]}):
                row["classification"] = decision["classification"]
                row["evidence"] = [decision["evidence"]]
                row["proposal"] = decision.get("proposal", row["proposal"])
                row["consequence"] = decision.get("consequence", row["consequence"])
                reviewed = True
        if row["classification"] == "likely defect":
            row["evidence"] = row["evidence"] or ["The source and effective winning fields do not match 1.5.3, and no exact reviewed decision establishes intent. A patch filename alone is not intent evidence."]
        for field, was_inherited in zip(row["lost"], inherited):
            field["baseline"] = "inherited" if was_inherited else "new in Classic"
            field["classification"] = (row["classification"] if reviewed else
                                       "benign" if benign_loss(row, field) else
                                       "intentional" if was_inherited else "likely defect")
        if row["classification"] == "likely defect" and not any(f["classification"] == "likely defect" for f in row["lost"]):
            row["classification"] = "intentional" if any(f["classification"] == "intentional" for f in row["lost"]) else "benign"
            row["evidence"] = ["All non-benign lost fields match 1.5.3. The new differences are benign metadata, child membership or display formatting, not a new gameplay loss."]
    return current


def ledger_matches(rows, ledger):
    """Attach exact record/EditorID mentions as leads, never blanket suppressions."""
    entries = [(entry, json.dumps(entry, ensure_ascii=False).casefold()) for entry in ledger.get("fix", [])]
    for row in rows:
        local_id, owner = row["record"].split(":", 1)
        needles = [row["record"], f"{owner}:{local_id}"]
        if row.get("edid"):
            needles.append(row["edid"].casefold())
        row["ledger_candidates"] = []
        for entry, text in entries:
            if any(needle in text for needle in needles):
                row["ledger_candidates"].append({"id": entry["id"], "status": entry.get("status"),
                                                 "evidence": entry.get("evidence", [])})


def rank(row):
    return (row["classification"] != "likely defect", PRIORITY.get(row["type"], 10),
            row["kind"] != "vmad", -row.get("new_fields", 0), row["record"], row["source"])


def exporter(paths, targets, work, name, index_only=False):
    plan, output = work / f"{name}-plan.json", work / f"{name}.jsonl"
    pending = output.with_suffix(".pending")
    dump(plan, {"paths": [str(p) for p in paths], "targets": sorted(targets) if targets is not None else None,
                "indexOnly": index_only})
    log_path = work / f"{name}.log"
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run(["dotnet", str(sf.PROJECT / "bin/Debug/net9.0/StaleForwards.dll"), str(plan), str(pending)],
                                stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"Mutagen export failed ({result.returncode}): {log_path}\n{log_path.read_text(encoding='utf-8-sig')}")
    pending.replace(output)
    return output


def read_jsonl(path, headers_only=False):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not headers_only or '"header":true' in line:
                yield json.loads(line)


def snapshot(instance, profile, work, name, reuse=False):
    paths = sf.release(instance, profile)
    fingerprint = [{"plugin": p.name, "path": sf.relative(p), "sha256": sf.digest(p)} for p in paths]
    stamp = work / f"{name}-inputs.json"
    same_inputs = stamp.exists() and json.loads(stamp.read_text(encoding="utf-8")) == fingerprint
    indexed = work / f"{name}-index.jsonl"
    if not (reuse and same_inputs and indexed.exists()):
        indexed = exporter(paths, None, work, name + "-index", True)
    chains = defaultdict(list)
    headers = {}
    for row in read_jsonl(indexed):
        if row.get("header"):
            headers[row["plugin"].casefold()] = row
        else:
            chains[row["key"].casefold()].append(row["plugin"].casefold())
    if set(headers) != {p.name.casefold() for p in paths}:
        raise ValueError(f"{name}: incomplete plugin index")
    targets = {key for key, names in chains.items() if sum(name not in VANILLA for name in names) >= 2}
    count_records = sum(len(names) for names in chains.values())
    exported = work / f"{name}.jsonl"
    if not (reuse and same_inputs and exported.exists()):
        exported = exporter(paths, targets, work, name)
    db_path = work / f"{name}.sqlite"
    db = sqlite3.connect(db_path)
    expected_count = sum(len(chains[k]) for k in targets)
    cached = (reuse and same_inputs and
              db.execute("SELECT name FROM sqlite_master WHERE name='record_order'").fetchone() is not None and
              db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == expected_count)
    excluded = Counter()
    if cached:
        exported_count = expected_count
        for row in read_jsonl(exported, headers_only=True):
            excluded.update(row["excluded_child_groups"])
    else:
        db.execute("DROP TABLE IF EXISTS records")
        db.execute("CREATE TABLE records (key TEXT, position INTEGER, payload TEXT)")
        positions = {p.name.casefold(): i for i, p in enumerate(paths)}
        exported_count = 0
        with db:
            for row in read_jsonl(exported):
                if row.get("header"):
                    excluded.update(row["excluded_child_groups"])
                    continue
                compact = {k: row[k] for k in ("plugin", "key", "type", "edid")}
                compact["key"] = compact["key"].casefold()
                compact["flat"] = canonical(row["fields"])
                db.execute("INSERT INTO records VALUES (?,?,?)", (compact["key"], positions[row["plugin"].casefold()], json.dumps(compact)))
                exported_count += 1
            db.execute("CREATE INDEX record_order ON records(key, position)")
        if exported_count != expected_count:
            db.close()
            raise ValueError(f"{name}: incomplete export: {exported_count} rows for {len(targets)} conflict chains")
    closures = master_closures(headers)
    owned = {p.name.casefold() for p in paths if list_owned(p)}
    patches = {p.name.casefold() for p in paths if is_patch(p)}
    findings = []
    try:
        cursor = db.execute("SELECT key,payload FROM records ORDER BY key,position")
        for _, group in itertools.groupby(cursor, key=lambda r: r[0]):
            chain = [json.loads(row[1]) for row in group]
            findings.extend(record_audit(chain, closures, owned, patches))
    finally:
        db.close()
    after = [{"plugin": p.name, "path": sf.relative(p), "sha256": sf.digest(p)} for p in paths]
    if after != fingerprint or sf.release(instance, profile) != paths:
        raise ValueError(f"{name}: plugin files or the release profile changed during the audit; rerun on a stable snapshot")
    dump(stamp, fingerprint)
    return findings, {"instance": sf.relative(instance), "profile": profile, "plugins": fingerprint,
                      "indexed_records": count_records, "conflict_records": len(targets), "exported_rows": exported_count,
                      "list_owned_plugins": sorted(owned), "patch_plugins": sorted(patches),
                      "excluded_child_groups": dict(excluded),
                      "missing_active_masters": sorted({m.casefold() for h in headers.values() for m in h["masters"]} - set(headers))}


def counts(rows):
    return {"findings": len(rows), "records": len({r["record"] for r in rows}),
            "fields": sum(len(r["lost"]) for r in rows),
            "by_kind": dict(Counter(r["kind"] for r in rows)),
            "by_classification": dict(Counter(r["classification"] for r in rows)),
            "by_baseline": dict(Counter(r.get("baseline", "baseline only") for r in rows)),
            "fields_by_classification": dict(Counter(f.get("classification", r["classification"]) for r in rows for f in r["lost"])),
            "fields_by_baseline": dict(Counter(f.get("baseline", "baseline only") for r in rows for f in r["lost"]))}


def render(report):
    lines = ["# Record conflict audit", "", "Goal: identify record changes and VMAD bindings lost by the release load order, without changing either instance.", "",
             "Run `python tools/audit/record_conflicts.py` to rebuild. Add `--reuse-export` to reuse hash-identical plugin exports.", "",
             "Counts are source-record-category findings. A record can occur in more than one category and can have several losing sources. Field counts are not unique defects.", ""]
    for name in ("classic", "original"):
        meta, summary = report["inputs"][name], report["counts"][name]
        lines += [f"## {name.capitalize()}", "", f"{len(meta['plugins'])} active plugins; {meta['indexed_records']} indexed record versions; {meta['conflict_records']} multi-mod record chains; {meta['exported_rows']} fully compared record versions.", "",
                  "```json", json.dumps(summary, indent=2), "```", ""]
    if report.get("review_decisions"):
        review = report["review_decisions"]
        lines += ["## Reviewed decisions", "", f"Exact reviewed field/value decisions: `{review['path']}`. SHA-256 `{review['sha256']}`.", "",
                  f"Replay with `python tools/audit/record_conflicts.py --reuse-export --decisions {review['path']}`.", ""]
    lines += ["## Interpretation", "", "A patch filename alone never proves intentional removal. Baselines use each source plugin's declared transitive masters, not its unrelated load-order predecessor. All non-vanilla source overrides are compared, including sources absent from the winning patch's master list.", "",
              "VMAD includes typed script attachments, properties, quest alias script bindings and fragments. Scalar quest alias definitions are also covered by patch deltas and plain conflicts. CHILD groups excluded by StaleForwards remain excluded; their major child records are compared independently.", "",
              "Condition changes are compared as AND combinations of intact OR groups, including predicate parameters, operators and values. Adding an AND gate or reordering intact groups is a carried blend, not a lost order field. A removed predicate, changed value or split OR group remains a finding.", "",
              "The same source value and effective winning value in 1.5.3 is classified intentional by the requested parity rule. Comparison uses original effective fields, not just old findings or plugin names. Mixed findings remain likely defects. This does not certify inherited conflicts as good gameplay. Ledger mentions are review leads, not blanket suppression evidence. Exact reviewed decisions pin the record, source, winner, category and all lost field values.", "",
              "Plain conflicts require two different non-vanilla override deltas and a non-patch winner. Patch detection includes list-owned providers, plugin filenames containing patch, Synthesis, DynDOLOD and Occlusion. The JSON records the full detected sets for review.", "",
              "## Top 10", ""]
    for i, row in enumerate(report["findings"][:10], 1):
        lines += [f"### {i}. {row['type']} {row.get('edid') or row['record']}", "",
                  f"`{row['record']}`. {row['classification']}; {row['baseline']}; {row['kind']}.", "",
                  f"Source `{row['source']}` loses {len(row['lost'])} fields to `{row['winner']}`. {row['carried_fields']} changed fields survive. {row['resolution']}.", "", row["consequence"], "",
                  *row["evidence"], "", row["proposal"], "",
                  "| Field | Source baseline | Source change | Winner |", "|---|---|---|---|"]
        for field in row["lost"][:20]:
            lines.append("| " + " | ".join(sf.cell(sf.brief(field[k])) for k in ("field", "base", "source", "winner")) + " |")
        if len(row["lost"]) > 20:
            lines.append(f"Full field list ({len(row['lost'])}) is in records.json.")
        lines += [""]
    lines += ["## All Classic findings", "", "| Type | Record | EditorID | Kind | Losing source | Winner | Lost fields | Classification | Baseline |", "|---|---|---|---|---|---|---:|---|---|"]
    for row in report["findings"]:
        lines.append("| " + " | ".join(sf.cell(v) for v in [row["type"], row["record"], row.get("edid") or "", row["kind"], row["source"], row["winner"], len(row["lost"]), row["classification"], row["baseline"]]) + " |")
    lines += ["", "All baseline findings and exact field values are retained in records.json. Inputs include ordered plugin paths and SHA-256 hashes.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, default=MO2)
    parser.add_argument("--original", type=Path, default=ORIGINAL)
    parser.add_argument("--profile", default=sf.PROFILE)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/conflict-audit")
    parser.add_argument("--reuse-export", action="store_true")
    parser.add_argument("--reclassify", action="store_true", help="Reclassify the previous report and original field cache after verifying all plugin hashes")
    parser.add_argument("--decisions", type=Path, help="JSON array of exact reviewed field-loss decisions")
    args = parser.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.reclassify:
        previous = json.loads((args.out / "records.json").read_text(encoding="utf-8"))
        current, original = previous["findings"], previous["original_findings"]
        current_meta, original_meta = previous["inputs"]["classic"], previous["inputs"]["original"]
        for instance, meta in ((args.current.resolve(), current_meta), (args.original.resolve(), original_meta)):
            paths = sf.release(instance, args.profile)
            actual = [{"plugin": p.name, "path": sf.relative(p), "sha256": sf.digest(p)} for p in paths]
            if actual != meta["plugins"] or meta["profile"] != args.profile or meta["instance"] != sf.relative(instance):
                raise ValueError("Report inputs changed; use --reuse-export or a fresh audit instead of --reclassify")
        current.sort(key=lambda row: row["record"])
    else:
        subprocess.run(["dotnet", "build", str(sf.PROJECT), "--nologo", "--verbosity", "quiet"], check=True)
        current, current_meta = snapshot(args.current.resolve(), args.profile, args.out, "classic", args.reuse_export)
        original, original_meta = snapshot(args.original.resolve(), args.profile, args.out, "original", args.reuse_export)
    decisions = json.loads(args.decisions.read_text(encoding="utf-8")) if args.decisions else []
    for decision in decisions:
        if decision["classification"] not in {"intentional", "benign", "likely defect"} or not decision["evidence"].strip():
            raise ValueError("Every decision requires an allowed classification and explicit evidence")
    history = sqlite3.connect(args.out / "original.sqlite")
    try:
        classify(current, original, decisions, history=history)
    finally:
        history.close()
    ledger = tomllib.loads((ROOT / "tools/upgrade/fixes.toml").read_text(encoding="utf-8"))
    ledger_matches(current, ledger)
    classify(original, original)
    for row in original:
        row["baseline"] = "1.5.3 baseline"
        for field in row["lost"]:
            field["baseline"] = "1.5.3 baseline"
    current.sort(key=rank)
    report = {"schema_version": 1, "inputs": {"classic": current_meta, "original": original_meta},
              "counts": {"classic": counts(current), "original": counts(original)},
              "review_decisions": {"path": sf.relative(args.decisions), "sha256": sf.digest(args.decisions)} if args.decisions else None,
              "findings": current, "original_findings": original}
    dump(args.out / "records.json", report)
    (args.out / "records.md").write_text(render(report), encoding="utf-8")
    print(json.dumps(report["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
