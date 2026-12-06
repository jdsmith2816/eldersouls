"""Read-only three-way audit of later overrides of every manifest replacement.

Typed fields come from pinned Mutagen getters, not raw FormID bytes. JSON retains
all findings; Markdown orders gameplay fields before appearance and text fields.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import re
import traceback
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "tools/upgrade/StaleForwards"
PROFILE = "1. Elder Souls"
EXTENSIONS = {".esp", ".esm", ".esl"}
MISSING = {"$absent": True}
BASE_MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def relative(path):
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def release(instance, profile):
    folder = instance / "profiles" / profile
    mods = [line[1:] for line in (folder / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("+")]
    found = {}
    for directory in [instance / "overwrite", *(instance / "mods" / name for name in mods), instance / "Stock Game/Data"]:
        if directory.is_dir():
            for path in directory.iterdir():
                if path.is_file() and path.suffix.lower() in EXTENSIONS:
                    found.setdefault(path.name.casefold(), path.resolve())
    active = {name.casefold(): name for name in BASE_MASTERS}
    for line in (folder / "plugins.txt").read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("*"):
            active[line[1:].casefold()] = line[1:]
    order = [line.strip() for line in (folder / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines()
             if line.strip() and not line.startswith("#")]
    names = list(dict.fromkeys([*BASE_MASTERS, *order, *active.values()]))
    paths = [found[name.casefold()] for name in names if name.casefold() in active]
    return paths


def overlay_plugins(paths, args):
    entries = [{"path": Path(path), "after": getattr(args, "insert_after", None)}
               for path in getattr(args, "overlay", [])]
    for directory in getattr(args, "overlay_dir", []):
        if not directory.is_dir():
            raise ValueError(f"Overlay directory does not exist: {directory}")
        plugins = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)
        if not plugins:
            raise ValueError(f"No top-level plugins in overlay directory: {directory}")
        entries.extend({"path": path, "after": getattr(args, "insert_after", None)} for path in plugins)
    manifest = getattr(args, "overlay_manifest", None)
    if manifest:
        rows = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError("Overlay manifest must be an array of {name, path, after?} objects.")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not isinstance(row.get("path"), str):
                raise ValueError("Each overlay manifest entry needs a plugin name and path.")
            path = manifest.parent / row["path"]
            if row["name"].casefold() != path.name.casefold():
                raise ValueError(f"Overlay name must match its file basename: {row['name']}, {path}")
            entries.append({"path": path, "after": row.get("after")})
    seen = set()
    for entry in entries:
        path = entry["path"].resolve()
        if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
            raise ValueError(f"Overlay must be an existing plugin file: {path}")
        if path.name.casefold() in seen:
            raise ValueError(f"Duplicate overlay plugin: {path.name}")
        if entry["after"] is not None and not isinstance(entry["after"], str):
            raise ValueError(f"Overlay after must be a plugin name: {path.name}")
        seen.add(path.name.casefold())
        entry["path"] = path
    result, applied, pending = list(paths), [], []
    slots = {path.name.casefold(): index for index, path in enumerate(result)}
    for entry in entries:
        path = entry["path"]
        slot = slots.get(path.name.casefold())
        if slot is None:
            if not entry["after"]:
                raise ValueError(f"New overlay plugin {path.name} requires --insert-after or a manifest after.")
            pending.append(entry)
        else:
            applied.append({"name": path.name, "path": relative(path), "action": "replace",
                            "replaced": relative(result[slot]), "after": None})
            result[slot] = path
    tails = {}
    while pending:
        deferred = []
        for entry in pending:
            path, after = entry["path"], entry["after"]
            anchor = tails.get(after.casefold(), after.casefold())
            slot = next((i for i, p in enumerate(result) if p.name.casefold() == anchor), None)
            if slot is None:
                deferred.append(entry)
                continue
            result.insert(slot + 1, path)
            tails[after.casefold()] = path.name.casefold()
            applied.append({"name": path.name, "path": relative(path), "action": "insert",
                            "replaced": None, "after": after})
        if len(deferred) == len(pending):
            raise ValueError(f"Overlay anchors are missing or cyclic: {[(e['path'].name, e['after']) for e in deferred]}")
        pending = deferred
    slots = {path.name.casefold(): index for index, path in enumerate(result)}
    for entry in applied:
        entry["position"] = slots[entry["name"].casefold()]
    return result, sorted(applied, key=lambda entry: entry["position"])


def inventory(manifest, original, current, preserved):
    result = []
    for mod in manifest["mod"]:
        if not mod.get("replaces"):
            continue
        row = {"mod": mod["name"], "replaces": mod["replaces"], "old_plugins": [], "new_plugins": []}
        if mod.get("source"):
            row["excluded_reason"] = "List-owned successor generated by a repository builder, not a third-party version upgrade."
        for side, instance, names in [("old", original, mod["replaces"]), ("new", current, [mod["name"]])]:
            for name in names:
                directory = instance / "mods" / name
                if side == "old" and not directory.is_dir():
                    directory = preserved / "mods" / name
                if not directory.is_dir():
                    if row.get("excluded_reason"):
                        continue
                    raise FileNotFoundError(f"Missing {side} mod folder: {directory}")
                row[side + "_plugins"].extend(sorted(path.resolve() for path in directory.rglob("*")
                                                         if path.is_file() and path.suffix.lower() in EXTENSIONS))
        result.append(row)
    return result


def changed_record_targets(old, new):
    sys.path.insert(0, str(ROOT / "tools/fix/serana"))
    from esp_raw import records

    def keyed(path):
        if path is None:
            return {}
        _, rows = records(str(path))
        return {f"{fid:06x}:{path.name.casefold() if owner == '<self>' else owner}": value
                for (owner, fid), value in rows.items()}

    before, after = keyed(old), keyed(new)
    return {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}


def fix_inventory(ledger, current_paths, historic_paths, existing):
    """Add installed fix sources, including list-owned patches and stable merges."""
    historic = {p.name.casefold(): p for p in historic_paths}
    covered = {p for item in existing if not item.get("excluded_reason") for p in item["new_plugins"]}
    targets, fixes = set(), defaultdict(set)
    names = {p.name.casefold() for p in current_paths + historic_paths} | {name.casefold() for name in BASE_MASTERS}
    for entry in ledger.get("fix", []):
        for affected in entry.get("affected", []):
            for name in names:
                patterns = (rf"{re.escape(name)}:([0-9a-f]{{6,8}})\b",
                            rf"\b([0-9a-f]{{6,8}}):{re.escape(name)}")
                for pattern in patterns:
                    for match in re.finditer(pattern, affected, re.IGNORECASE):
                        key = f"{int(match[1], 16):06x}:{name}"
                        targets.add(key)
                        fixes[key].add(entry["id"])
    mods = {entry["mod"].casefold() for entry in ledger.get("fix", [])}
    items = []
    for path in current_paths:
        owned = path.parent.name.startswith("Elder Souls - ")
        generated = path.stem.casefold() in {"synthesis", "occlusion", "dyndolod"}
        if path in covered or generated or not (owned or path.parent.name.casefold() in mods or "merged" in path.stem.casefold()):
            continue
        item = {"mod": path.parent.name + " / " + path.name, "replaces": [path.parent.name],
                "old_plugins": [historic[path.name.casefold()]] if path.name.casefold() in historic else [],
                "new_plugins": [path], "fix_source": True}
        if not owned:
            item["targets"] = targets.copy()
            if path.name.casefold() not in {name.casefold() for name in BASE_MASTERS}:
                item["targets"].update(changed_record_targets(historic.get(path.name.casefold()), path))
            targets.update(item["targets"])
        items.append(item)
    return items, targets, {key: sorted(ids) for key, ids in fixes.items()}


def merge_provenance(instance, paths):
    active = {path.name.casefold() for path in paths}
    files = {file for path in paths for file in path.parent.glob("merge*/merge.json")}
    profiles = instance / "tools/zEdit/profiles"
    if profiles.is_dir():
        files.update(profiles.rglob("merges.json"))
    sources = defaultdict(set)
    for file in files:
        value = json.loads(file.read_text(encoding="utf-8-sig"))
        for definition in value if isinstance(value, list) else [value]:
            carrier = definition.get("filename", "").casefold()
            if carrier not in active:
                continue
            for source in definition.get("plugins", []):
                sources[source["filename"].casefold()].add(carrier)
    return {name: sorted(carriers) for name, carriers in sources.items()}, sorted(files)


def export(paths, targets, work, name, edids=()):
    plan = work / (name + "-plan.json")
    output = work / (name + ".jsonl")
    dump(plan, {"paths": [str(p) for p in dict.fromkeys(paths)],
                "targets": sorted(targets) if targets is not None else None, "edids": sorted(edids)})
    with (work / (name + ".log")).open("w", encoding="utf-8") as log:
        subprocess.run(["dotnet", str(PROJECT / "bin/Debug/net9.0/StaleForwards.dll"), str(plan), str(output)],
                       check=True, stdout=log, stderr=subprocess.STDOUT)
    records, headers = defaultdict(dict), {}
    with output.open(encoding="utf-8-sig") as stream:
        for line in stream:
            row = json.loads(line)
            path = str(Path(row["path"]).resolve())
            if row.get("header"):
                headers[path] = row
            else:
                row["key"] = row["key"].casefold()
                records[path][row["key"]] = row
    return records, headers


def index_edids(records):
    grouped = defaultdict(list)
    for key, row in records.items():
        if row.get("edid"):
            grouped[(row["type"], row["edid"].casefold())].append(key)
    return {identity: keys[0] for identity, keys in grouped.items() if len(keys) == 1}


def pair_records(old, new):
    old_names, new_names = index_edids(old), index_edids(new)
    pairs, used = [], set()
    for key, row in old.items():
        identity = (row["type"], (row.get("edid") or "").casefold())
        target = new_names.get(identity) if row.get("edid") and old_names.get(identity) == key else None
        if target is None and key in new:
            other = new[key]
            other_identity = (other["type"], (other.get("edid") or "").casefold())
            if row["type"] == other["type"] and (not row.get("edid") or not other.get("edid")
                    or row["edid"].casefold() == other["edid"].casefold() or other_identity not in old_names):
                target = key
        if target in used:
            raise ValueError(f"Ambiguous record pairing: {key} to {target}")
        pairs.append((key, target))
        if target:
            used.add(target)
    pairs.extend((None, key) for key in new.keys() - used)
    return pairs


def normalize(value, mapping, indices=False):
    if isinstance(value, dict):
        indices = indices or bool(value.get("UseAliases")) or bool(value.get("UsePackageData"))
        if isinstance(value.get("GivenPath"), str) and "DataRelativePath" in value:
            path = value["GivenPath"].replace("/", "\\").casefold()
            path = path.removeprefix("data\\")
            return {"$asset": path} if path else None
        if set(value) == {"Index", "Link"}:
            return {"$index": value["Index"]} if indices else normalize(value["Link"], mapping)
        if "$form" in value or "$record" in value:
            kind = "$form" if "$form" in value else "$record"
            key = value[kind].casefold()
            return None if key == "null" else {kind: mapping.get(key, key)}
        return {key: normalize(item, mapping, indices) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item, mapping, indices) for item in value]
    return value


def element_key(value):
    if isinstance(value, dict):
        if "Stage" in value and "StageIndex" in value:
            return f"Stage={value['Stage']},Entry={value['StageIndex']}"
        if "FragmentName" in value and "Index" in value and "Flags" in value:
            return f"Phase={value['Index']},Flags={value['Flags']}"
        binding = value.get("Property")
        if isinstance(binding, dict) and "Alias" in binding and "Object" in binding:
            return "Alias=" + json.dumps([binding["Object"], binding["Alias"]], sort_keys=True, separators=(",", ":"))
        for key in ("$form", "$record", "Ref", "Actor", "ID", "AliasID", "Index", "Name", "PropertyName", "Faction", "Perk", "Spell", "Item", "Reference", "Key"):
            if key in value:
                identity = value[key]
                if key == "Item" and isinstance(identity, dict) and "Item" in identity:
                    identity = identity["Item"]
                return key + "=" + json.dumps(identity, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        data = value.get("Data")
        if isinstance(data, dict) and any("Function" in key for key in data):
            return "condition=" + json.dumps(data, sort_keys=True, separators=(",", ":"))
        if isinstance(data, dict):
            for key in ("Reference", "Item"):
                if key in data:
                    return key + "=" + json.dumps(data[key], sort_keys=True, separators=(",", ":"))
    return None


def flatten(value, path=""):
    result = {}
    if isinstance(value, dict) and not any(key.startswith("$") for key in value):
        if not value:
            return result
        for key, item in value.items():
            result.update(flatten(item, path + "." + key if path else key))
    elif isinstance(value, list):
        keys = [element_key(item) for item in value]
        semantic = bool(value) and all(key is not None for key in keys)
        seen = Counter()
        if semantic and path.rsplit(".", 1)[-1] in {"Conditions", "Packages", "PackageData", "Stages", "Entries", "Responses"}:
            result[path + ".@order"] = keys
        for index, item in enumerate(value):
            key = keys[index] if semantic else str(index)
            seen[key] += 1
            suffix = f"#{seen[key]}" if seen[key] > 1 else ""
            result.update(flatten(item, f"{path}[{key}{suffix}]"))
    elif value is not None:
        result[path] = value
    return result


def verdict(base, old, new, later, old_build):
    if later == new:
        return None
    if old == new:
        return "intentional" if later != base and later != old else None
    if later == old and old != base:
        return "stale forward"
    if later == base and new != base:
        return "possible stale" if old_build else "base reversion, provenance unknown"
    if later != old and later != new and later != base:
        return "intentional"
    return None


def relevance(row):
    field = row["field"].casefold()
    record_type = row["type"]
    root = field.split(".", 1)[0].split("[", 1)[0]
    if root in {"editorid", "name", "description", "shortname", "height", "weight"} or root.startswith(("model", "texture", "face", "hair", "head", "tint")):
        return 5
    if field.startswith("$record") or any(term in field for term in ("virtualmachine", "script", "propert", "package", "perk", "spell", "faction", "playerlevel", "health", "magicka", "stamina", "level", "skill", "combat", "configuration", "aidata", "actoreffect")):
        return 0
    if record_type in {"Quest", "Package", "Spell", "Perk", "Faction", "LeveledItem", "LeveledNpc", "LeveledSpell", "MagicEffect", "Scene", "DialogResponses"}:
        return 1
    if record_type == "Npc" and not any(term in field for term in ("face", "hair", "head", "texture", "tint", "weight", "height", "name")):
        return 2
    if any(term in field for term in ("model", "texture", "face", "hair", "head", "tint", "name", "description", "text", "sound")):
        return 5
    return 3


def proposal(plugin, verdict_name):
    if verdict_name == "intentional":
        return "Preserve the later plugin's own edit unless its authoring intent is contradicted."
    name = plugin.casefold()
    if any(term in name for term in ("synthesis", "dyndolod", "occlusion")):
        return "Rerun this generated output after the final source and list patches. Do not hand-edit its generated records."
    if "general patch" in name:
        return "Thread NEW through tools/fix/groupb.py into the General Patch, preserving its unrelated list edits."
    if "merged" in name:
        return "Update the source list patch used by the merge, mirror the change through its stable FormID map, and add a tools/upgrade/fixes.toml ledger entry."
    return "Carry NEW in an existing list patch or a new patch plugin after this third-party patch; preserve its own edits and add a tools/upgrade/fixes.toml ledger entry."


def field_rows(base, old, new, later, old_later, mappings):
    values = [flatten(normalize((row or {}).get("fields", {}), mapping))
              for row, mapping in zip((base, old, new, later, old_later), mappings)]
    for field in sorted(set().union(*(value.keys() for value in values[:4]))):
        b, o, n, l, historic = [value.get(field, MISSING) for value in values]
        old_build = old_later is not None and historic == l
        kind = verdict(b, o, n, l, old_build)
        if kind:
            yield {"field": field, "base": b, "old": o, "new": n, "later": l,
                   "verdict": kind, "old_build_evidence": "same field in the historical downstream plugin" if old_build else None}


def merge_maps(old, new, pairs, old_merged, new_merged):
    old_map, new_map, current_map, historic_map = {}, {}, {}, {}
    old_ids, new_ids = index_edids(old_merged), index_edids(new_merged)
    carriers = {}
    for old_key, new_key in pairs:
        key = new_key or old_key
        row = new.get(new_key) or old[old_key]
        if old_key:
            old_map[old_key] = key
        if new_key:
            new_map[new_key] = key
        historic_identity = old.get(old_key) or row
        identities = [(r["type"], r["edid"].casefold()) for r in (row, historic_identity) if r.get("edid")]
        old_identity = (historic_identity["type"], (historic_identity.get("edid") or "").casefold())
        if old_identity in old_ids:
            historic_map[old_ids[old_identity]] = key
        match = next((new_ids[identity] for identity in identities if identity in new_ids), None)
        if match:
            current_map[match] = key
            carriers[key] = match
    return old_map, new_map, current_map, historic_map, carriers


def audit_pair(item, source_records, current_records, historic_records, current_paths, historic_paths):
    old = {key: row for path in item["old_plugins"] for key, row in source_records[str(path)].items()}
    new = {key: row for path in item["new_plugins"] for key, row in source_records[str(path)].items()}
    relocations = item.get("relocations", {})
    relocated_keys = {row["key"] for row in relocations.values()}
    new = {key: row for key, row in new.items() if key not in relocated_keys}
    new.update((row["key"], row) for key, row in relocations.items() if key in old)
    pairs = pair_records(old, new)
    current_carriers = {name for names in item.get("merge_carriers", {}).values() for name in names}
    historic_carriers = {name for names in item.get("historic_merge_carriers", {}).values() for name in names}
    merged = {key: row for path in current_paths if "merged" in path.stem.casefold() or path.name.casefold() in current_carriers
              for key, row in current_records[str(path)].items()}
    old_merged = {key: row for path in historic_paths if "merged" in path.stem.casefold() or path.name.casefold() in historic_carriers
                  for key, row in historic_records[str(path)].items()}
    om, nm, cm, hm, carriers = merge_maps(old, new, pairs, old_merged, merged)
    om = {**{key: row["key"] for key, row in relocations.items()}, **om}
    current_map = {**nm, **cm}
    historic_map = {**om, **hm}
    slots = {path.name.casefold(): i for i, path in enumerate(current_paths)}
    historic_by_name = {path.name.casefold(): historic_records[str(path)] for path in historic_paths}
    findings, record_changes = [], []
    old_plugin_names = {path.name.casefold() for path in item["old_plugins"]}
    new_plugin_names = {path.name.casefold() for path in item["new_plugins"]}
    eligible_carriers = {name for source in old_plugin_names | new_plugin_names
                         for name in item.get("merge_carriers", {}).get(source, [])}
    if not eligible_carriers:
        eligible_carriers = {merged[merged_key]["plugin"].casefold() for source_key, merged_key in carriers.items()
                             if source_key.split(":", 1)[-1] in old_plugin_names | new_plugin_names}
    coverage = Counter()
    for old_key, new_key in pairs:
        old_row, new_row = old.get(old_key), new.get(new_key)
        row = new_row or old_row
        key = new_key or old_key
        plugin = (new_row or old_row)["plugin"].casefold()
        position = slots.get(plugin)
        merged_key = carriers.get(key)
        is_carried = position is None and bool(eligible_carriers)
        if is_carried:
            position = next((i for i, path in enumerate(current_paths) if path.name.casefold() in eligible_carriers), None)
        if position is None:
            # Removed plugins use their old predecessor/successor's current slot.
            alternatives = [slots[name] for name in old_plugin_names | new_plugin_names if name in slots]
            if alternatives:
                position = min(alternatives)
            elif item.get("assumed_slot") is not None:
                position = item["assumed_slot"]
        status = "added" if old_row is None else "removed" if new_row is None else (
            "moved" if old_key != new_key else "unchanged" if normalize(old_row["fields"], om) == normalize(new_row["fields"], nm) else "changed")
        if new_row and new_row["fields"].get("IsDeleted"):
            status = "deleted"
        coverage[status] += 1
        if status != "unchanged":
            record_changes.append({"record": key, "old_key": old_key, "new_key": new_key,
                                   "type": row["type"], "edid": row["edid"], "status": status})
        if is_carried and new_row and merged_key is None and new_key.split(":", 1)[-1] in new_plugin_names:
            for carrier in eligible_carriers:
                carrier_path = current_paths[slots[carrier]]
                findings.append({"plugin": carrier_path.name, "provider": relative(carrier_path), "record": key,
                                 "source_record": key, "type": row["type"], "edid": row["edid"], "field": "$record",
                                 "old_source": relative(old_row["path"]) if old_row else None,
                                 "new_source": relative(new_row["path"]), "base_provider": None, "base": MISSING,
                                 "old": old_key or MISSING, "new": new_key, "later": MISSING, "winning": True,
                                 "verdict": "unmapped merged definition", "relevance": 0,
                                 "proposal": "Check the source's merge map and mirror NEW into the existing merge through its stable FormID map; add a fix-ledger entry."})
        if position is None:
            coverage["inactive_unmerged_records"] += 1
            continue
        target = merged_key if is_carried and merged_key else (new_key or old_key)
        base, base_plugin = None, None
        for path in current_paths[:position]:
            candidate = current_records[str(path)].get(target)
            if candidate:
                base, base_plugin = candidate, path.name
        if base is None and old_key and old_key.split(":", 1)[-1].casefold() not in old_plugin_names:
            owner = old_key.split(":", 1)[-1].casefold()
            for path in historic_paths:
                if path.name.casefold() != owner:
                    continue
                candidate = historic_records[str(path)].get(old_key)
                if candidate:
                    base, base_plugin = candidate, path.name
        comparison_new = new_row or base
        comparison_old = old_row or base
        start = position if is_carried else position + 1
        for path in current_paths[start:]:
            candidates = {k: current_records[str(path)][k] for k in {target, old_key, new_key} - {None}
                          if k in current_records[str(path)]}
            for later_key, later in candidates.items():
                coverage["later_record_overrides"] += 1
                historic = historic_by_name.get(path.name.casefold(), {})
                old_later = historic.get(later_key) or historic.get(old_key)
                metadata = {"plugin": path.name, "provider": relative(path), "record": later_key,
                            "source_record": key, "type": row["type"], "edid": row["edid"],
                            "old_source": relative(old_row["path"]) if old_row else (relative(item["old_plugins"][0]) if item["old_plugins"] else None),
                            "new_source": relative(new_row["path"]) if new_row else (relative(item["new_plugins"][0]) if item["new_plugins"] else None),
                            "base_plugin": base_plugin, "base_provider": relative(base["path"]) if base else None, "record_status": status,
                            "winning": not any(later_key in current_records[str(p)] for p in current_paths[slots[path.name.casefold()] + 1:])}
                removed_definition = old_row and new_row is None and old_key.split(":", 1)[-1].casefold() in old_plugin_names
                moved_identity = old_key and new_key and old_key != new_key and later_key == old_key and old_key.split(":", 1)[-1].casefold() in old_plugin_names
                deletion = new_row and new_row["fields"].get("IsDeleted") and not (comparison_old or {}).get("fields", {}).get("IsDeleted")
                retained_deletion = (comparison_old or {}).get("fields", {}).get("IsDeleted") and not (comparison_new or {}).get("fields", {}).get("IsDeleted") and later["fields"].get("IsDeleted")
                if not removed_definition and not moved_identity and not deletion and not retained_deletion:
                    for field in field_rows(base, comparison_old, comparison_new, later, old_later,
                                            (current_map, om, nm, current_map, historic_map)):
                        finding = {**metadata, **field}
                        finding["proposal"] = proposal(path.name, field["verdict"])
                        finding["relevance"] = relevance(finding)
                        findings.append(finding)
                if old_row and new_row is None and old_key.split(":", 1)[-1].casefold() in old_plugin_names:
                    findings.append({**metadata, "field": "$record", "base": MISSING,
                                     "old": old_key, "new": MISSING, "later": later_key,
                                     "verdict": "removed definition override", "relevance": 0,
                                     "proposal": "Review the obsolete override and its references against Group B's typed audit; a later override can resurrect a removed definition."})
                if moved_identity:
                    findings.append({**metadata, "field": "$record", "base": MISSING,
                                     "old": old_key, "new": new_key, "later": later_key,
                                     "verdict": "moved identity override", "relevance": 0,
                                     "proposal": "Rebase the obsolete FormID override and its references onto NEW's identity in a list patch; cross-check the candidate typed-reference audit."})
                if deletion and not later["fields"].get("IsDeleted"):
                    findings.append({**metadata, "field": "$record", "base": bool((base or {}).get("fields", {}).get("IsDeleted")),
                                     "old": bool((old_row or {}).get("fields", {}).get("IsDeleted")), "new": True, "later": False,
                                     "verdict": "deleted record resurrected", "relevance": 0,
                                     "proposal": "Review NEW's deletion and the later resurrection with the typed-reference audit before changing the list patch."})
                if retained_deletion and not removed_definition and not moved_identity:
                    base_deleted = bool((base or {}).get("fields", {}).get("IsDeleted"))
                    old_build = bool((old_later or {}).get("fields", {}).get("IsDeleted"))
                    kind = verdict(base_deleted, True, False, True, old_build)
                    findings.append({**metadata, "field": "$record.IsDeleted", "base": base_deleted,
                                     "old": True, "new": False, "later": True, "verdict": kind, "relevance": 0,
                                     "proposal": proposal(path.name, kind)})
    winners = {key: (path, record) for path in current_paths for key, record in current_records[str(path)].items()}
    effective_fields = {}
    for finding in findings:
        if finding["winning"] or finding["verdict"] not in {
                "stale forward", "possible stale", "base reversion, provenance unknown", "deleted record resurrected"}:
            continue
        winner_path, winner = winners[finding["record"]]
        if finding["record"] not in effective_fields:
            effective_fields[finding["record"]] = flatten(normalize(winner["fields"], current_map))
        field = finding["field"]
        if field in {"$record", "$record.IsDeleted"}:
            effective = winner["fields"]["IsDeleted"]
        else:
            effective = effective_fields[finding["record"]].get(field, MISSING)
        if effective == finding["new"]:
            finding.update(prior_verdict=finding["verdict"], verdict="shadowed (not effective)",
                           shadowing_plugin=winner_path.name, shadowing_provider=relative(winner_path),
                           effective_value=effective,
                           proposal="No repair needed for this field; the final winning plugin restores NEW.")
    findings.sort(key=lambda r: (r["relevance"], r["plugin"].casefold(), r["record"], r["field"]))
    return {"mod": item["mod"], "replaces": item["replaces"],
            "old_plugins": [relative(p) for p in item["old_plugins"]],
            "new_plugins": [relative(p) for p in item["new_plugins"]],
            "added_plugins": sorted(new_plugin_names - old_plugin_names),
            "removed_plugins": sorted(old_plugin_names - new_plugin_names),
            "coverage": dict(coverage), "counts": dict(Counter(r["verdict"] for r in findings)),
            "record_changes": record_changes, "findings": findings}


def audit_mod(item, source_records, current_records, historic_records, current_paths, historic_paths):
    if item.get("excluded_reason"):
        return {"mod": item["mod"], "replaces": item["replaces"], "excluded_reason": item["excluded_reason"],
                "old_plugins": [relative(p) for p in item["old_plugins"]],
                "new_plugins": [relative(p) for p in item["new_plugins"]],
                "added_plugins": [], "removed_plugins": [], "renamed_plugins": [], "coverage": {},
                "counts": {}, "record_changes": [], "findings": []}
    if "targets" in item:
        source_records = defaultdict(dict, {path: {key: row for key, row in rows.items() if key in item["targets"]}
                                           for path, rows in source_records.items()})
    old = {p.name.casefold(): p for p in item["old_plugins"]}
    new = {p.name.casefold(): p for p in item["new_plugins"]}
    old_definitions = {key: row for path in item["old_plugins"] for key, row in source_records[str(path)].items()
                       if key.split(":", 1)[-1] == path.name.casefold()}
    new_definitions = {key: row for path in item["new_plugins"] for key, row in source_records[str(path)].items()
                       if key.split(":", 1)[-1] == path.name.casefold()}
    old_ids, new_ids = index_edids(old_definitions), index_edids(new_definitions)
    relocations = {old_key: new_definitions[new_ids[identity]] for identity, old_key in old_ids.items()
                   if identity in new_ids and old_key != new_ids[identity]}
    pairs = [(old.get(name), new.get(name)) for name in sorted(old.keys() | new.keys())]
    removed = [a for a, b in pairs if a and not b]
    added = [b for a, b in pairs if b and not a]
    renames = []
    if len(removed) == len(added) == 1:
        a, b = removed[0], added[0]
        old_ids = set(index_edids(source_records[str(a)]))
        new_ids = set(index_edids(source_records[str(b)]))
        if old_ids & new_ids:
            pairs = [(x, y) for x, y in pairs if x != a and y != b] + [(a, b)]
            renames.append({"old": a.name, "new": b.name, "evidence": "unique type/EditorID overlap"})
    findings, changes, coverage = [], [], Counter()
    for a, b in pairs:
        subset = {**item, "old_plugins": [a] if a else [], "new_plugins": [b] if b else [], "relocations": relocations}
        result = audit_pair(subset, source_records, current_records, historic_records, current_paths, historic_paths)
        findings.extend(result["findings"])
        if item.get("fix_source"):
            findings[:] = [row for row in findings if row.get("old") != row.get("new")]
        changes.extend(result["record_changes"])
        coverage.update(result["coverage"])
    findings.sort(key=lambda r: (r["relevance"], r["plugin"].casefold(), r["record"], r["field"]))
    return {"mod": item["mod"], "replaces": item["replaces"],
            "old_plugins": [relative(p) for p in item["old_plugins"]],
            "new_plugins": [relative(p) for p in item["new_plugins"]],
            "added_plugins": sorted(new.keys() - old.keys()), "removed_plugins": sorted(old.keys() - new.keys()),
            "renamed_plugins": renames, "coverage": dict(coverage),
            "counts": dict(Counter(r["verdict"] for r in findings)), "record_changes": changes, "findings": findings}


def render(report):
    lines = ["# Stale forwards audit", "", f"Read-only {report.get('mode', 'manifest')} comparison against `{report['current']}` and baseline `{report['original']}`.", "",
             "Counts are field findings, not distinct records. A stale forward is evidence of an old value, not proof that the curator wants NEW.",
             "If OLD or NEW lacks an override, its effective value inherits base; an absent override is not an empty record.",
             "A possible stale finding has the same field value in the historical downstream plugin. That is historical evidence, not a plugin build-date claim.",
             "Intentional means the later value differs from base, OLD, and NEW. It describes an independent edit, not curator approval.", "",
             "Arrays use semantic identities where available; condition/package/entry order is retained. Unordered spell/faction/perk/property sets ignore order.",
             "Moved records pair by unique record type and EditorID. Unmatched identities remain added or removed; no guessed relocation is applied.",
             "Inactive optional plugins have no downstream load-order slot unless an active merge carries their records.", ""]
    lines += ["A stale or reverting field is shadowed (not effective) when the final winning plugin restores NEW. "
              "Shadowed findings remain listed but do not contribute to stale/possible counts or a failing exit code.", ""]
    lines += ["## Fixed records and list-owned patch coverage", "",
              "Every active plugin is a possible downstream overrider, regardless of its manifest or ledger membership.",
              "Additional source comparisons cover installed list-owned plugins and ledger record identities in other installed providers.",
              "Generated Synthesis, DynDOLOD and Occlusion plugins are downstream evidence, not authoritative fix sources.", ""]
    for path in report.get("list_owned_plugins", []):
        lines.append(f"- `{path}`")
    lines += ["", "### Pending or inactive list-owned plugins", ""]
    for path in report.get("inactive_list_owned_plugins", []):
        lines.append(f"- `{path}` is not active and cannot currently win. Use a staged overlay to audit its proposed load-order slot.")
    lines += ["", "### Winning disagreements on changed fields", "",
              "Independent edits remain disagreements, not proven bugs. Fix IDs identify ledger records where available; manifest-only changes have no fix ID.", "",
              "| Fix IDs | Source | Winning plugin | Record | Field | Expected | Winning | Assessment |",
              "|---|---|---|---|---|---|---|---|"]
    for row in report.get("winning_disagreements", []):
        lines.append("| " + " | ".join(cell(value) for value in (
            ", ".join(row["fix_ids"]) or "manifest/source delta", row["mod"], row["plugin"], row["record"],
            row["field"], brief(row["new"]), brief(row["later"]), row["verdict"])) + " |")
    lines.append("")
    lines += ["## Staged overlays", ""]
    for entry in report.get("overlays", []):
        lines.append(f"- `{entry['name']}`: {entry['action']} at zero-based slot {entry['position']}; "
                     f"path `{entry['path']}`; SHA-256 `{entry['sha256']}`."
                     + (f" After `{entry['after']}`." if entry["after"] else f" Replaces `{entry['replaced']}`."))
    if not report.get("overlays"):
        lines.append("None.")
    lines += ["", "## Excluded child groups", "",
              "These are additive plugin group containers, not overridable record fields. Missing children do not delete earlier records.",
              "Counts are excluded record-property occurrences across unique exported input files, including empty containers.", ""]
    for field, count in sorted(report.get("excluded_child_groups", {}).items()):
        lines.append(f"- `{field}`: {count}.")
    lines += ["", "## Summary", "", "| Upgraded mod | Old/new plugins | Stale | Possible | Shadowed | Intentional | Other |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for mod in report["mods"]:
        c = mod["counts"]
        other = sum(v for k, v in c.items() if k not in {"stale forward", "possible stale", "intentional", "shadowed (not effective)"})
        lines.append(f"| {mod['mod']} | {len(mod['old_plugins'])}/{len(mod['new_plugins'])} | {c.get('stale forward', 0)} | {c.get('possible stale', 0)} | {c.get('shadowed (not effective)', 0)} | {c.get('intentional', 0)} | {other} |")
    for mod in report["mods"]:
        if mod.get("excluded_reason"):
            lines.append(f"- {mod['mod']}: {mod['excluded_reason']}")
    lines += ["", "## Top 10 findings", ""]
    for row in report["top_findings"]:
        lines.append(f"- {row['verdict']}. {row['mod']}, `{row['plugin']}`, `{row['record']}` ({row['edid']}), `{row['field']}`. OLD {brief(row['old'])}; NEW {brief(row['new'])}; later {brief(row['later'])}.")
        lines.append(f"  Files: OLD `{row.get('old_source')}`, NEW `{row.get('new_source')}`, later `{row['provider']}`, base `{row.get('base_provider')}`.")
    lines += ["", "## Manual xEdit delta spot-check", "",
              "Use the list's `MO2/tools/xEdit/SSEEdit64.exe` 4.1.5f against an isolated scratch Data folder, never the live instance.",
              "Copy the exact OLD plugin and its masters from the files above into that folder. Keep NEW outside it.",
              "Load OLD, right-click its file, choose Create delta patch using..., select the exact NEW file, and name the output UpgradeDelta.esu.",
              "Save only the delta and close xEdit. Reopen OLD, UpgradeDelta.esu, the other mod's masters, and the exact later compatibility/list patch above.",
              "Find each listed record and field. Inspect OLD, delta's NEW, and the later value side by side. For a merged source, match the listed EditorID and stable merged identity.",
              "Drag only an approved changed field into the appropriate list patch. Do not forward the entire record or overwrite an intentional field.",
              "The delta contains changed whole records, new records, and deleted markers for records absent from NEW. It does not merge later intentional edits.",
              "Loading a renamed delta last can clobber unrelated later fields. An .esu is for inspection and is not loaded by the game.",
              "The pinned source has -script support, but its delta handler requires an Open dialog and filename prompt. No native headless delta API was found; no SDA delta was generated.",
              "Sources: [xEdit delta documentation](https://github.com/TES5Edit/TES5Edit/blob/xedit-4.1.5f/whatsnew.md#create-delta-patch-using), "
              "[4.1.5f UI and delta construction](https://github.com/TES5Edit/TES5Edit/blob/xedit-4.1.5f/xEdit/xeMainForm.pas#L3471-L3531), "
              "[delta record deletion and ITM removal](https://github.com/TES5Edit/TES5Edit/blob/xedit-4.1.5f/xEdit/xeMainForm.pas#L20603-L20673), "
              "[script mode](https://github.com/TES5Edit/TES5Edit/blob/xedit-4.1.5f/xEdit/xeInit.pas#L618-L629).", ""]
    reference = report["reference_audit"]
    lines += ["", "## Reference cross-check", "",
              f"Status: {reference['status']}. Typed-reference problems: {len(reference.get('problems', []))}.",
              f"Details: `{reference.get('report', 'not run')}`; a copy is `references.json`.", ""]
    for mod in report["mods"]:
        lines += [f"## {mod['mod']}", "", f"Coverage: `{json.dumps(mod['coverage'], sort_keys=True)}`.", "",
                  "OLD plugins: " + (", ".join(f"`{p}`" for p in mod["old_plugins"]) or "none") + ".", "",
                  "NEW plugins: " + (", ".join(f"`{p}`" for p in mod["new_plugins"]) or "none") + ".", ""]
        lines += [f"Plugin changes: added `{mod.get('added_plugins', [])}`, removed `{mod.get('removed_plugins', [])}`, renamed `{mod.get('renamed_plugins', [])}`.", ""]
        if mod.get("reference_problems"):
            lines += ["### Related typed-reference problems", ""]
            for problem in mod["reference_problems"]:
                lines.append(f"- `{problem['Plugin']}` `{problem['Record']}` references `{problem['Target']}`: {problem['Reason']} ({problem['Type']}).")
            lines.append("")
        if mod.get("ledger"):
            lines += ["### Fix ledger entries to re-check", ""]
            for entry in mod["ledger"]:
                lines += [f"- `{entry['id']}` [{entry['status']}, {entry['version']}]. {entry['recheck']}",
                          f"  Apply: {entry['apply']}"]
            lines.append("")
        if mod.get("excluded_reason"):
            lines += [mod["excluded_reason"], ""]
            continue
        if not mod["findings"]:
            lines += ["No stale, possible stale, or independent later-field edits found.", ""]
        effective_findings = [r for r in mod["findings"] if r["verdict"] != "shadowed (not effective)"]
        shadowed = [r for r in mod["findings"] if r["verdict"] == "shadowed (not effective)"]
        if shadowed:
            lines += ["### Shadowed (not effective)", "",
                      "| Plugin | Record | Field | Earlier verdict | Final plugin restoring NEW |",
                      "|---|---|---|---|---|"]
            for row in shadowed:
                lines.append("| " + " | ".join(cell(row[key]) for key in
                             ("plugin", "record", "field", "prior_verdict", "shadowing_plugin")) + " |")
            lines.append("")
        for plugin in dict.fromkeys(r["plugin"] for r in effective_findings):
            lines += [f"### {plugin}", "", "| Record | Field | Base | OLD | NEW | Later | Verdict |", "|---|---|---|---|---|---|---|"]
            rows = [r for r in effective_findings if r["plugin"] == plugin]
            for row in rows:
                lines.append("| " + " | ".join([f"`{row['record']}` {row['edid'] or ''}", cell(row["field"]),
                              *(cell(json.dumps(row[k], ensure_ascii=False, sort_keys=True)) for k in ("base", "old", "new", "later")), row["verdict"]]) + " |")
            lines += ["", *dict.fromkeys(r["proposal"] for r in rows), ""]
    return "\n".join(lines)


def cell(value):
    return str(value).replace("|", "&#124;").replace("\n", "<br>").replace("`", "&#96;")


def brief(value):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) < 180 else text[:177] + "..."


def input_plugins(value, current, work, label):
    path = Path(value)
    if not path.exists() and (current / "downloads" / path).is_file():
        path = current / "downloads" / path
    path = path.resolve()
    if path.is_dir():
        plugins = sorted(p.resolve() for p in path.rglob("*") if p.is_file() and p.suffix.lower() in EXTENSIONS)
    elif path.is_file() and path.suffix.lower() in EXTENSIONS:
        plugins = [path]
    elif path.is_file():
        target = work / "archives" / label / digest(path)
        members = []
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                for member in archive.infolist():
                    if not member.is_dir() and PurePosixPath(member.filename.replace("\\", "/")).suffix.lower() in EXTENSIONS:
                        members.append((member.filename, archive.read(member)))
        else:
            sys.path.insert(0, str(ROOT / "tools/reconstruct"))
            from paths import SEVENZIP
            if not SEVENZIP:
                raise ValueError("Non-ZIP archives need tools/local.toml's configured Wabbajack 7-Zip extractor.")
            listed = subprocess.run([str(SEVENZIP), "l", "-slt", "-sccUTF-8", str(path)],
                                    check=True, capture_output=True).stdout.decode("utf-8-sig").replace("\r\n", "\n")
            for block in listed.split("\n\n"):
                fields = dict(line.split(" = ", 1) for line in block.splitlines() if " = " in line)
                member = fields.get("Path", "")
                if PurePosixPath(member.replace("\\", "/")).suffix.lower() in EXTENSIONS and fields.get("Folder") != "+":
                    data = subprocess.run([str(SEVENZIP), "x", "-so", str(path), member], check=True, capture_output=True).stdout
                    members.append((member, data))
        plugins = []
        for name, data in members:
            member = PurePosixPath(name.replace("\\", "/"))
            if member.is_absolute() or ".." in member.parts or ":" in str(member):
                raise ValueError(f"Unsafe archive member: {name}")
            destination = target.joinpath(*member.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            plugins.append(destination.resolve())
    else:
        raise FileNotFoundError(path)
    duplicates = [name for name, count in Counter(p.name.casefold() for p in plugins).items() if count > 1]
    if duplicates:
        choices = [relative(p) for p in plugins if p.name.casefold() in duplicates]
        raise ValueError(f"Input has multiple installer variants of {duplicates}; pass the selected extracted plugin or folder instead: {choices}")
    if not plugins:
        raise ValueError(f"No plugins in {path}")
    return plugins, path


def ledger_entries(item, ledger):
    names = {name.casefold() for name in [item["mod"], *item["replaces"]]}
    return [entry for entry in ledger.get("fix", []) if entry["mod"].casefold() in names]


def run(args):
    current, work = args.current.resolve(), args.out.resolve()
    ad_hoc = bool(getattr(args, "mod", None))
    original = (args.original or (current if ad_hoc else ROOT / "lanes/original")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    manifest = tomllib.loads(args.manifest.read_text(encoding="utf-8"))
    current_paths = release(current, args.profile)
    current_merges, merge_files = merge_provenance(current, current_paths)
    current_paths, overlays = overlay_plugins(current_paths, args)
    providers = {p.name.casefold(): p for p in current_paths}
    extra_inputs = [args.manifest]
    if getattr(args, "overlay_manifest", None):
        extra_inputs.append(args.overlay_manifest)
    if ad_hoc:
        match = next((m for m in manifest["mod"] if args.mod in [m["name"], *m.get("replaces", [])]), {})
        installed_name = match.get("name", args.mod)
        installed = current / "mods" / installed_name
        if not installed.is_dir():
            installed = current / "mods" / args.mod
        old_plugins, old_input = input_plugins(args.old, current, work, "old")
        new_plugins, new_input = input_plugins(args.new or installed, current, work, "new")
        items = [{"mod": args.mod, "replaces": match.get("replaces", [args.mod]),
                  "old_plugins": old_plugins, "new_plugins": new_plugins}]
        if getattr(args, "new", None):
            old_names = {p.name.casefold() for p in old_plugins}
            items[0]["assumed_slot"] = min((i for i, p in enumerate(current_paths) if p.name.casefold() in old_names), default=len(current_paths))
        extra_inputs.extend(p for p in (old_input, new_input) if p.is_file())
        historic_paths = release(original, args.profile)
        if not getattr(args, "original_explicit", False) and original == current:
            known_old = any(p.name.casefold() in providers and digest(p) == digest(providers[p.name.casefold()]) for p in old_plugins)
            if not known_old:
                historic_paths = []
    else:
        items = inventory(manifest, original, current, ROOT / ".scratch/groupb/combined/originals")
        historic_paths = release(original, args.profile)
    historic_merges, historic_merge_files = merge_provenance(original, historic_paths)
    extra_inputs.extend([*merge_files, *historic_merge_files])
    for item in items:
        item["merge_carriers"] = current_merges
        item["historic_merge_carriers"] = historic_merges
    if not ad_hoc or not getattr(args, "new", None):
        for item in items:
            item["new_plugins"] = [providers.get(p.name.casefold(), p) for p in item["new_plugins"]]
    source_paths = list(dict.fromkeys(p for item in items if not item.get("excluded_reason")
                                      for side in ("old_plugins", "new_plugins") for p in item[side]))
    ledger_path = getattr(args, "ledger", ROOT / "tools/upgrade/fixes.toml")
    ledger = tomllib.loads(ledger_path.read_text(encoding="utf-8"))
    record_fixes = {}
    if not ad_hoc:
        additional, fix_targets, record_fixes = fix_inventory(ledger, current_paths, historic_paths, items)
        items.extend(additional)
        extra_sources = list(dict.fromkeys(p for item in additional for side in ("old_plugins", "new_plugins")
                                          for p in item[side]))
        owned_sources = {p for item in additional if "targets" not in item
                         for side in ("old_plugins", "new_plugins") for p in item[side]}
        source_paths = list(dict.fromkeys([*source_paths, *owned_sources]))
    else:
        extra_sources, fix_targets = [], set()
    extra_inputs.append(ledger_path)
    extra_inputs.extend(instance / "profiles" / args.profile / name
                        for instance in {current, original} for name in ("modlist.txt", "plugins.txt", "loadorder.txt"))
    paths = list(dict.fromkeys([*source_paths, *extra_sources, *current_paths, *historic_paths, *extra_inputs]))
    before = {str(p): digest(p) for p in paths}
    with (work / "build.log").open("w", encoding="utf-8") as log:
        subprocess.run(["dotnet", "build", str(PROJECT), "--nologo", "--verbosity", "quiet"], check=True,
                       stdout=log, stderr=subprocess.STDOUT)
    sources, source_headers = export(source_paths, None, work, "sources")
    targeted_sources, targeted_headers = export([p for p in extra_sources if p not in source_paths],
                                                fix_targets, work, "fix-sources")
    sources.update(targeted_sources)
    source_headers.update(targeted_headers)
    targets = {key for records in sources.values() for key in records}
    edids = {row["edid"] for records in sources.values() for row in records.values() if row.get("edid")}
    carrier_names = {name for sources in (current_merges, historic_merges) for names in sources.values() for name in names}
    merged_paths = [p for p in current_paths + historic_paths if "merged" in p.stem.casefold() or p.name.casefold() in carrier_names]
    merged, _ = export(merged_paths, targets, work, "merge-identities", edids)
    targets.update(key for records in merged.values() for key in records)
    current_records, current_headers = export(current_paths, targets, work, "current")
    historic_records, historic_headers = export(historic_paths, targets, work, "original")
    excluded_child_groups = Counter()
    for header in (source_headers | current_headers | historic_headers).values():
        excluded_child_groups.update(header.get("excluded_child_groups", {}))
    mods = [audit_mod(item, sources, current_records, historic_records, current_paths, historic_paths) for item in items]
    for item, mod in zip(items, mods):
        mod["ledger"] = ledger_entries(item, ledger)
    all_findings = [{"mod": mod["mod"], **row} for mod in mods for row in mod["findings"]]
    for row in all_findings:
        row["fix_ids"] = record_fixes.get(row.get("source_record", row["record"]), [])
    disagreements = sorted((row for row in all_findings
                            if row["winning"] and row["old"] != row["new"]),
                           key=lambda row: (row["relevance"], row["verdict"] == "intentional",
                                            row["record"], row["plugin"], row["field"]))
    type_priority = {name: index for index, name in enumerate(("Npc", "Package", "Spell", "Perk", "Faction", "Quest", "MagicEffect", "LeveledItem", "LeveledNpc", "LeveledSpell"))}
    ordered = sorted((r for r in all_findings if r["verdict"] not in {"intentional", "shadowed (not effective)"}),
                     key=lambda r: (r["relevance"], type_priority.get(r["type"], 20), r["verdict"] != "stale forward",
                                    not r["winning"], r["mod"], r["record"], r["field"]))
    top, top_records = [], set()
    for row in ordered:
        identity = row["mod"], row["plugin"], row["record"]
        if identity not in top_records:
            top.append(row)
            top_records.add(identity)
        if len(top) == 10:
            break
    reference = {"command": "python tools/fix/groupb.py --audit-only", "status": "not run"}
    if not args.skip_reference_audit:
        reference_path = work / "references.json"
        if overlays or ad_hoc and getattr(args, "new", None):
            candidate_paths = list(current_paths)
            if ad_hoc and getattr(args, "new", None):
                old_names = {p.name.casefold() for p in items[0]["old_plugins"]}
                new_by_name = {p.name.casefold(): p for p in items[0]["new_plugins"]}
                candidate_paths = [new_by_name.get(p.name.casefold(), p) for p in current_paths
                                   if p.name.casefold() not in old_names or p.name.casefold() in new_by_name]
                added = [p for name, p in new_by_name.items() if name not in providers]
                if added:
                    position = min((i for i, p in enumerate(current_paths) if p.name.casefold() in old_names), default=len(candidate_paths))
                    candidate_paths[position:position] = added
            plan = work / "candidate-references-plan.json"
            dump(plan, [str(p) for p in candidate_paths])
            command = ["dotnet", "run", "--project", str(ROOT / "tools/fix/GroupBVerify"), "--", str(plan), str(reference_path)]
            reference["scope"] = "candidate graph with staged overlays" if overlays else "candidate graph; added plugins assumed enabled at the old mod's slot"
        else:
            command = [sys.executable, str(ROOT / "tools/fix/groupb.py"), "--audit-only"]
            reference_path = ROOT / ".scratch/groupb/combined/applied-references.json"
            reference["scope"] = "installed release graph"
        previous_reference_stamp = reference_path.stat().st_mtime_ns if reference_path.exists() else None
        with (work / "reference-audit.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(command, env={**os.environ, "ES_MO2": str(current)}, stdout=log, stderr=subprocess.STDOUT)
        if not reference_path.exists() or reference_path.stat().st_mtime_ns == previous_reference_stamp:
            raise RuntimeError("Typed reference audit did not produce a fresh report; see reference-audit.log")
        references = json.loads(reference_path.read_text(encoding="utf-8"))
        reference.update(status="completed", command=command, exit_code=result.returncode,
                         problems=references["problems"], report=relative(reference_path))
        dump(work / "references.json", references)
    for mod in mods:
        source_names = {Path(p).name.casefold() for p in mod["old_plugins"] + mod["new_plugins"]}
        keys = {r["record"].casefold() for r in mod["record_changes"]}
        mod["reference_problems"] = [problem for problem in reference.get("problems", [])
                                     if problem["Target"].casefold() in keys
                                     or problem["Target"].split(":", 1)[-1].casefold() in source_names]
    changed = [relative(p) for p in paths if before[str(p)] != digest(p)]
    if changed:
        raise RuntimeError(f"Inputs changed during audit; rerun after the owner finishes: {changed}")
    counts = dict(Counter(r["verdict"] for r in all_findings))
    for entry in overlays:
        entry["sha256"] = before[str(providers[entry["name"].casefold()])]
    report = {"schema": 1, "mode": "ad-hoc" if ad_hoc else "manifest", "current": relative(current),
              "original": relative(original), "profile": args.profile, "overlays": overlays,
              "current_load_order": [relative(p) for p in current_paths],
              "excluded_child_groups": dict(excluded_child_groups),
              "manifest_sha256": before[str(args.manifest)], "ledger": relative(ledger_path),
              "input_sha256": {relative(p): before[str(p)] for p in paths},
              "total_mods": len(mods), "plugin_mods": sum(bool(m["old_plugins"] or m["new_plugins"]) for m in mods),
              "counts": counts, "reference_audit": reference, "top_findings": top, "mods": mods}
    report["winning_disagreements"] = disagreements
    report["list_owned_plugins"] = [relative(p) for p in current_paths
                                    if p.parent.name.startswith("Elder Souls - ") or "merged" in p.stem.casefold()
                                    or p.stem.casefold() in {"synthesis", "occlusion"}]
    active_names = {p.name.casefold() for p in current_paths}
    report["inactive_list_owned_plugins"] = sorted(relative(p) for folder in (current / "mods").glob("Elder Souls - *")
                                                   for p in folder.glob("*") if p.suffix.lower() in EXTENSIONS
                                                   and p.name.casefold() not in active_names)
    report["exit_code"] = 1 if any(value for key, value in counts.items() if key not in {"intentional", "shadowed (not effective)"}) or reference.get("problems") or reference.get("exit_code", 0) else 0
    dump(work / "report.json", report)
    (work / "report.md").write_text(render(report), encoding="utf-8")
    if not getattr(args, "json", False):
        print(json.dumps({"mods": report["total_mods"], "plugin_mods": report["plugin_mods"], "counts": counts}))
        for mod in mods:
            if mod["old_plugins"] or mod["new_plugins"]:
                print(mod["mod"], json.dumps(mod["counts"], sort_keys=True))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''Modes:
  Manifest: python tools/upgrade/stale_forwards.py
  Installed update: --mod NAME --old path/to/old.esp
  Before installation: --mod NAME --old old.zip --new candidate.7z
  Staged repairs: --overlay-dir .scratch/groupb/combined/first/out/"Elder Souls - Patches"
Overlays replace active same-named plugins in place. New names require --insert-after
or --overlay-manifest, an array of {name, path, after?}; paths are manifest-relative.
Overlay directories scan top-level plugins only. Overlay the mirrored merged plugin,
not inactive merge-input fixes. Reports list applied paths, slots, and SHA-256 hashes.
OLD and NEW accept a plugin, an MO2 mod folder, or an archive. Archive basenames
can resolve in the selected instance's downloads folder. Multiple installer
variants with the same plugin name require an explicitly selected plugin/folder.
Exit codes: 0 no reverting findings; 1 stale/reverting/reference findings; 2 error.
Reports always go to --out/report.md and report.json. --json prints the JSON too.
Repository-built manifest successors are explicitly excluded; ad-hoc inputs are
always audited. No instance, profile, plugin or fix-ledger file is changed.''')
    parser.add_argument("--current", type=Path, default=ROOT / "MO2")
    parser.add_argument("--original", type=Path, help="Historical instance for downstream provenance; manifest default lanes/original.")
    parser.add_argument("--manifest", type=Path, default=ROOT / "tools/upgrade/manifest.toml")
    parser.add_argument("--ledger", type=Path, default=ROOT / "tools/upgrade/fixes.toml")
    parser.add_argument("--mod", help="Ad-hoc upgrade's MO2 mod name.")
    parser.add_argument("--old", type=Path, help="Old plugin, mod folder, or archive.")
    parser.add_argument("--new", type=Path, help="New plugin, folder, or candidate archive; defaults to installed version.")
    parser.add_argument("--overlay", type=Path, action="append", default=[], help="Staged replacement or new plugin; repeatable.")
    parser.add_argument("--overlay-dir", type=Path, action="append", default=[], help="Directory of top-level staged plugins; repeatable, not recursive.")
    parser.add_argument("--overlay-manifest", type=Path, help="JSON array of {name, path, after?}; paths relative to this file.")
    parser.add_argument("--insert-after", help="Insert new CLI overlay plugins after this active plugin, in argument order.")
    parser.add_argument("--profile", default=PROFILE)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/stale-forwards")
    parser.add_argument("--json", action="store_true", help="Print the complete machine-readable report.")
    parser.add_argument("--skip-reference-audit", action="store_true", help="Skip the separate typed-reference check.")
    args = parser.parse_args()
    if bool(args.mod) != bool(args.old) or args.new and not args.mod:
        parser.error("--mod and --old must be supplied together; --new requires them.")
    if args.insert_after and not (args.overlay or args.overlay_dir):
        parser.error("--insert-after requires --overlay or --overlay-dir.")
    args.original_explicit = args.original is not None
    try:
        report = run(args)
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        if args.json:
            print(json.dumps({"error": str(error), "exit_code": 2}))
        else:
            print(f"Audit failed: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
