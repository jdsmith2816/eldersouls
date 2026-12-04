"""Render zMerge definitions and reject a remerge that changes stable record identities."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Plugin
from paths import MO2, instance_processes


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    text = json.dumps(value, indent=2) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def source_keys(mapping, cache):
    result = {}
    for owner, assigned in cache.items():
        reverse = {value.upper(): key.upper() for key, value in mapping.get(owner, {}).items()}
        if len(reverse) != len(mapping.get(owner, {})):
            raise ValueError(f"Duplicate mapped target in {owner}")
        for target in assigned:
            target = target.upper()
            key = owner + ":" + reverse.get(target, target)
            if key in result:
                raise ValueError(f"Duplicate source identity {key}")
            result[key] = target
    return result


def check(name, metadata, plugin_path, baseline):
    previous = baseline["merges"][name]
    mapping = load(metadata / "map.json")
    cache = load(metadata / "fidCache.json")
    problems = []
    for field, actual in (("map", mapping), ("fidCache", cache)):
        expected = previous[field]
        for owner in expected:
            before = expected[owner]
            after = actual.get(owner)
            equal = sorted(before) == sorted(after) if field == "fidCache" and isinstance(after, list) else before == after
            if not equal:
                problems.append(f"{field} changed for {owner}")
        for owner in actual.keys() - expected.keys():
            allowed = (name == "Monsters Merged" and owner == "Monsters Merged - Fixes.esp"
                       and actual[owner] == ({} if field == "map" else []))
            if not allowed:
                problems.append(f"Unexpected merge input or allocated identities in {field}: {owner}")
    old_keys = source_keys(previous["map"], previous["fidCache"])
    new_keys = source_keys(mapping, cache)
    for key in sorted(old_keys.keys() | new_keys.keys()):
        if old_keys.get(key) != new_keys.get(key):
            problems.append(f"Source identity moved: {key}: {old_keys.get(key)} -> {new_keys.get(key)}")
    plugin = Plugin(plugin_path)
    owners = plugin.masters + [plugin_path.name]
    rows = [[owners[r.fid >> 24], f"{r.fid & 0xFFFFFF:06X}", r.type, r.text(b"EDID")]
            for r in plugin.records()]
    expected = {(owner, fid): (kind, edid) for owner, fid, kind, edid in previous["records"]}
    actual = {(owner, fid): (kind, edid) for owner, fid, kind, edid in rows}
    if len(actual) != len(rows):
        problems.append("Duplicate merged record identity")
    for key in sorted(expected.keys() | actual.keys()):
        if expected.get(key) != actual.get(key):
            problems.append(f"Merged identity changed: {key}: {expected.get(key)} -> {actual.get(key)}")
    baseline_missing = []
    for key, target in new_keys.items():
        merged_key = (plugin_path.name, target)
        if merged_key not in expected:
            baseline_missing.append({"source": key, "mergedFormId": target})
        elif merged_key not in actual:
            problems.append(f"Mapped record missing in merged plugin: {key} -> {target}")
    return {"merge": name, "sourceIdentities": len(old_keys), "mergedRecords": len(rows),
            "baselineMissingMappedRecords": baseline_missing, "problems": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    stage = sub.add_parser("stage", help="Render definitions; write to the instance only with --install")
    stage.add_argument("--lane", type=Path, default=MO2)
    stage.add_argument("--out", type=Path, default=ROOT / ".scratch/monsters-fix/merge/definition")
    stage.add_argument("--install", action="store_true")
    audit = sub.add_parser("check", help="Compare candidate metadata and plugin against the committed identities")
    audit.add_argument("--merge", choices=["Monsters Merged", "New Equippables Merged"], default="Monsters Merged")
    audit.add_argument("--metadata", type=Path, required=True)
    audit.add_argument("--plugin", type=Path)
    audit.add_argument("--report", type=Path, default=ROOT / ".scratch/monsters-fix/merge/identity-check.json")
    args = parser.parse_args()
    definition = load(HERE / "merge-definition.json")
    if args.command == "check":
        plugin = args.plugin or args.metadata.parent / (args.merge + ".esp")
        report = check(args.merge, args.metadata, plugin, load(HERE / "merge-identities.json"))
        save(args.report, report)
        print(f"{report['mergedRecords']} merged records; {len(report['problems'])} identity problems")
        raise SystemExit(bool(report["problems"]))
    lane = args.lane.resolve()
    profile = lane / "tools/zEdit/profiles" / definition["profile"]
    current = load(profile / "merges.json") if (profile / "merges.json").is_file() else []
    replacements, sources = {}, []
    for item in definition["merges"]:
        rendered = copy.deepcopy(item)
        for entry in rendered["plugins"]:
            source = lane / entry.pop("sourcePath")
            sources.append({"merge": item["name"], "plugin": entry["filename"],
                            "source": str(source), "exists": source.is_file(),
                            "visibleForXEdit": (lane / entry["dataFolder"] / entry["filename"]).is_file()})
            entry["dataFolder"] = str(lane / entry["dataFolder"]) + "\\"
        replacements[item["name"]] = rendered
    output = [replacements.pop(item["name"], item) for item in current]
    output.extend(replacements.values())
    save(args.out / "merges.json", output)
    save(args.out / "sources.json", sources)
    if args.install:
        if instance_processes(lane):
            raise ValueError("Close the selected lane before installing the zMerge definitions")
        if any(not row["exists"] for row in sources):
            raise ValueError("A recorded source plugin is absent; see sources.json")
        target = profile / "merges.json"
        backup = args.out / "original-merges.json"
        if target.exists() and not backup.exists():
            save(backup, load(target))
        save(target, output)
    print(f"Rendered {len(definition['merges'])} definitions; {sum(not r['exists'] for r in sources)} absent sources")


if __name__ == "__main__":
    main()
