"""Read-only Papyrus provider, contract, call and VMAD audit of Classic and 1.5.3.

Run: python tools/audit/script_conflicts.py
All exported third-party content and reports stay below --out in .scratch.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import configparser
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from tools.reconstruct.paths import MAIN, ORIGINAL, instance_path, local_path
from tools.reconstruct.wjlib import BsaReader
from tools.reconstruct.esp_edit import Record
from tools.recreate.death.scan import papyrus
from tools.recreate.death.scan.inventory import vmad, walk
from tools.upgrade.stale_forwards import BASE_MASTERS


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def relative(path):
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def ini(path):
    result = configparser.ConfigParser(strict=False, interpolation=None)
    if path.is_file():
        result.read_string(path.read_text(encoding="utf-8-sig", errors="replace"))
    return result


def release(instance, profile):
    """Return low-to-high loose roots, active plugins, and mounted archives.

    MO2 serializes modlist.txt highest priority first. Same-named BSAs first
    resolve through that loose VFS; their members then compete by plugin order.
    INI archives load before plugin-associated archives. Loose scripts win last.
    """
    folder = instance_path(instance, "profiles_directory", instance / "profiles") / profile
    mods = instance_path(instance, "mod_directory", instance / "mods")
    game = instance_path(instance, "gamePath", instance / "Stock Game")
    overwrite = instance_path(instance, "overwrite_directory", instance / "overwrite")
    enabled = [s[1:] for s in (folder / "modlist.txt").read_text(encoding="utf-8-sig").splitlines() if s.startswith("+")]
    roots = [("Stock Game", game / "Data"), *((name, mods / name) for name in reversed(enabled)), ("overwrite", overwrite)]
    files = {}
    archive_copies = defaultdict(list)
    for priority, (mod, root) in enumerate(roots):
        if not root.is_dir():
            continue
        for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
            if path.is_file():
                row = dict(mod=mod, path=relative(path), priority=priority)
                files[path.name.casefold()] = row
                if path.suffix.casefold() == ".bsa":
                    archive_copies[path.name.casefold()].append(row)
    active = dict.fromkeys(s.casefold() for s in BASE_MASTERS)
    active.update(dict.fromkeys(s[1:].casefold() for s in (folder / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if s.startswith("*")))
    order = [s.strip().casefold() for s in (folder / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines() if s.strip() and not s.startswith("#")]
    names = list(dict.fromkeys([*(s.casefold() for s in BASE_MASTERS), *order, *active]))
    plugins = [files[name] for name in names if name in active and name in files]
    missing_plugins = [name for name in names if name in active and name not in files]
    mounted = []
    settings = ini(folder / "Skyrim.ini")
    custom = ini(folder / "SkyrimCustom.ini")
    for section in custom.sections():
        if not settings.has_section(section):
            settings.add_section(section)
        for key, value in custom.items(section):
            settings.set(section, key, value)
    for key in ("sResourceArchiveList", "sResourceArchiveList2"):
        for name in settings.get("Archive", key, fallback="").split(","):
            name = name.strip().casefold()
            if name in archive_copies and name not in mounted:
                mounted.append(name)
    for plugin in plugins:
        stem = Path(plugin["path"]).stem.casefold()
        matched = sorted(name for name in archive_copies if name == stem + ".bsa" or name.startswith(stem + " - "))
        for name in matched:
            if name not in mounted:
                mounted.append(name)
    archives = []
    for rank, name in enumerate(mounted):
        for row in archive_copies[name]:
            archives.append({**row, "archive_rank": rank, "vfs_visible": row == files[name]})
    return dict(roots=roots, plugins=plugins, archives=archives,
                inactive_archives=[row for name, rows in archive_copies.items() if name not in mounted for row in rows],
                missing_plugins=missing_plugins)


def script_contract(data):
    """One hash-owned contract includes signatures, defaults and typed call sites."""
    parsed = papyrus.pex(data)
    objects = {}
    for obj in parsed["objects"]:
        types = {v["name"].casefold(): v["type"].casefold() for v in obj["variables"]}
        types.update({p["name"].casefold(): p["type"].casefold() for p in obj["properties"]})
        variables = {v["name"].casefold(): v for v in obj["variables"]}
        properties = {}
        for prop in obj["properties"]:
            default = variables.get(prop.get("auto_var", "").casefold(), {}).get("value", {"kind": 0, "value": None})
            properties[prop["name"].casefold()] = dict(type=prop["type"].casefold(), flags=prop["flags"], default=default)
        functions = {}
        calls = []
        writes = set()
        functions_to_read = [(st["name"], f["name"], f) for st in obj["states"] for f in st["functions"]]
        functions_to_read += [("@property", prop["name"] + "." + accessor, prop[accessor]) for prop in obj["properties"] for accessor in ("get", "set") if accessor in prop]
        for state, name, fn in functions_to_read:
            identity = state.casefold() + "::" + name.casefold()
            fn_types = {**types, **{n.casefold(): t.casefold() for n, t in fn["params"] + fn["locals"]}, "self": obj["name"].casefold()}
            body = [{"op": i["op"], "args": i["args"]} for i in fn["instructions"]]
            functions[identity] = dict(name=name, state=state, returns=fn["returns"].casefold(),
                                       params=[t.casefold() for _, t in fn["params"]],
                                       parameter_names=[n for n, _ in fn["params"]],
                                       native=bool(fn["flags"] & 1), global_function=bool(fn["flags"] & 2),
                                       body_sha256=digest(json.dumps(body, sort_keys=True).encode()),
                                       event_name=name.casefold().startswith("on"))
            for ins in fn["instructions"]:
                args = [a["value"] for a in ins["args"]]
                op = ins["op"]
                if op == "propset":
                    writes.add(str(args[0]).casefold())
                if op == "assign" and str(args[0]).casefold() in variables:
                    writes.add(str(args[0]).casefold())
                if op == "callstatic":
                    target, method, receiver = str(args[0]).casefold(), str(args[1]).casefold(), None
                elif op == "callmethod":
                    receiver, method = str(args[1]), str(args[0]).casefold()
                    target = fn_types.get(receiver.casefold(), "?" + receiver.casefold())
                elif op == "callparent":
                    target, method, receiver = obj["parent"].casefold(), str(args[0]).casefold(), "parent"
                else:
                    continue
                calls.append(dict(function=identity, op=op, target=target, method=method, receiver=receiver,
                                  arguments=ins["args"][4:] if op in ("callmethod", "callstatic") else ins["args"][3:]))
        objects[obj["name"].casefold()] = dict(parent=obj["parent"].casefold(), auto_state=obj["auto_state"].casefold(),
            states=[s["name"].casefold() for s in obj["states"]], properties=properties, functions=functions,
            calls=calls, writes=sorted(writes))
    return dict(code_sha256=papyrus.code_sha256(data), source=parsed["header"]["source"], objects=objects)


def compare(winner, loser):
    result = dict(missing_objects=[], missing_states=[], missing_properties=[], changed_properties=[],
                  missing_functions=[], changed_signatures=[], changed_bodies=[], missing_calls=[])
    for name, obj in loser["objects"].items():
        current = winner["objects"].get(name)
        if current is None:
            result["missing_objects"].append(name)
            continue
        result["missing_states"] += [f"{name}:{s}" for s in obj["states"] if s not in current["states"]]
        for prop, value in obj["properties"].items():
            if prop not in current["properties"]:
                result["missing_properties"].append(dict(object=name, name=prop, declaration=value))
            elif value != current["properties"][prop]:
                result["changed_properties"].append(dict(object=name, name=prop, loser=value, winner=current["properties"][prop]))
        for fn, value in obj["functions"].items():
            if fn not in current["functions"]:
                result["missing_functions"].append(dict(object=name, function=fn, signature=value))
            else:
                new = current["functions"][fn]
                if any(value[k] != new[k] for k in ("returns", "params", "native", "global_function")):
                    result["changed_signatures"].append(dict(object=name, function=fn, loser=value, winner=new))
                if value["body_sha256"] != new["body_sha256"]:
                    result["changed_bodies"].append(f"{name}:{fn}")
        current_calls = {(c["function"], c["op"], c["target"], c["method"]) for c in current["calls"]}
        missing = {(c["function"], c["op"], c["target"], c["method"]) for c in obj["calls"]} - current_calls
        result["missing_calls"] += [dict(object=name, function=f, op=op, target=t, method=m) for f, op, t, m in sorted(missing)]
    return result


def providers(layout, out, cache):
    scripts = defaultdict(list)
    errors = []
    data_paths = {}
    for archive in layout["archives"]:
        reader = BsaReader(ROOT / archive["path"])
        try:
            for member in reader.files:
                if member.startswith("scripts\\") and member.endswith(".pex"):
                    row = {**archive, "member": member, "kind": "bsa", "eligible": archive["vfs_visible"]}
                    scripts[member.replace("\\", "/").casefold()].append(row)
        finally:
            reader.close()
    for priority, (mod, root) in enumerate(layout["roots"]):
        directory = root / "Scripts"
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.suffix.casefold() == ".pex":
                name = path.relative_to(root).as_posix().casefold()
                scripts[name].append(dict(mod=mod, path=relative(path), priority=priority, kind="loose", eligible=True))
    # Read each archive once, including hidden copies of a same-named archive.
    by_archive = defaultdict(list)
    for copies in scripts.values():
        for row in copies:
            by_archive[row["path"] if row["kind"] == "bsa" else None].append(row)
    for path, rows in by_archive.items():
        reader = BsaReader(ROOT / path) if path else None
        try:
            for row in rows:
                raw = reader.read(row["member"]) if reader else (ROOT / row["path"]).read_bytes()
                sha = digest(raw)
                row["sha256"] = sha
                data_paths.setdefault(sha, (row["path"], row.get("member")))
                if sha not in cache:
                    try:
                        cache[sha] = script_contract(raw)
                    except (AssertionError, IndexError, KeyError, ValueError, struct.error) as exc:
                        cache[sha] = dict(error=repr(exc))
                if "error" in cache[sha]:
                    errors.append(dict(provider=row, error=cache[sha]["error"]))
                else:
                    row["code_sha256"] = cache[sha]["code_sha256"]
        finally:
            if reader:
                reader.close()
    for name, rows in scripts.items():
        rows.sort(key=lambda r: (r["eligible"], r["kind"] == "loose", r.get("archive_rank", r["priority"]), r["priority"], r["path"].casefold()))
    return dict(scripts), errors, data_paths


def attachments(layout):
    """Effective record VMADs, including aliases. Absent later VMADs erase earlier ones."""
    records, errors = {}, []
    for plugin in layout["plugins"]:
        path = ROOT / plugin["path"]
        data = path.read_bytes()
        header = Record(next(walk(data))[1])
        masters = [v.rstrip(b"\0").decode("cp1252") for t, v in header.subs if t == b"MAST"] + [path.name]
        def resolve(fid):
            if not fid:
                return None
            index = fid >> 24
            return f"{masters[index].casefold()}:{fid & 0xffffff:06x}" if index < len(masters) else f"unresolved:{path.name}:{fid:08x}"
        for tag, raw, _, _ in walk(data):
            if tag == b"TES4":
                continue
            flags, fid = struct.unpack_from("<II", raw, 8)
            key = resolve(fid)
            if not flags & 0x40000 and b"VMAD" not in raw and key not in records:
                continue
            record = Record(raw)
            value = record.get(b"VMAD")
            if not value or flags & 0x20:
                records.pop(key, None)
                continue
            row = dict(key=key, type=record.type, edid=record.text(b"EDID"), plugin=path.name, path=relative(path))
            try:
                row["scripts"] = vmad(value, resolve, quest=tag == b"QUST")
                records[key] = row
            except (AssertionError, IndexError, ValueError, struct.error) as exc:
                records.pop(key, None)
                errors.append({**row, "error": repr(exc), "vmad_sha256": digest(value)})
    return records, errors


def object_index(scripts, contracts):
    result = {}
    for name, rows in scripts.items():
        winner = rows[-1]
        for obj, value in contracts.get(winner["sha256"], {}).get("objects", {}).items():
            result[obj] = (value, winner)
    return result


def declarations(name, index, seen=None):
    seen = set() if seen is None else seen
    if name in seen or name not in index:
        return {}
    seen.add(name)
    obj, _ = index[name]
    return {**declarations(obj["parent"], index, seen), **obj["properties"]}


def property_audit(records, index):
    stale, unset, missing_scripts = [], [], []
    usage = defaultdict(list)
    for record in records.values():
        for script in record["scripts"]:
            if script.get("status", 0) == 3:
                continue
            name = script["name"].casefold()
            props = declarations(name, index)
            location = {k: record[k] for k in ("key", "type", "edid", "plugin")}
            if "alias_attachment" in script:
                location["alias"] = script["alias_attachment"]
            if name not in index:
                missing_scripts.append(dict(script=name, **location))
                continue
            supplied = {p["name"].casefold(): p for p in script["properties"]}
            usage[name].append(dict(location=location, supplied=supplied))
            for prop, value in supplied.items():
                if prop not in props:
                    stale.append(dict(script=name, property=prop, value=value, provider=index[name][1], **location))
    for name, uses in usage.items():
        props = declarations(name, index)
        for prop, declaration in props.items():
            supplied = [u for u in uses if prop in u["supplied"]]
            if supplied:
                continue
            default = declaration["default"]["value"]
            obj, winner = index[name]
            writes = prop in obj["writes"] or f"::{prop}_var" in obj["writes"]
            # Computed accessors and PEX defaults do not require VMAD initialization.
            if not declaration["flags"] & 4 or default not in (None, "", 0, False):
                status = "computed_or_default"
            elif writes:
                status = "runtime_assignment"
            else:
                status = "no_serialized_value"
            unset.append(dict(script=name, property=prop, declaration=declaration, status=status,
                              attachments=len(uses), examples=[u["location"] for u in uses[:5]], provider=winner))
    return dict(stale=stale, unset=unset, missing_scripts=missing_scripts, attached_scripts=len(usage),
                attachment_count=sum(len(v) for v in usage.values()))


def call_audit(scripts, contracts, index):
    result = {}
    for copies in scripts.values():
        for provider in copies:
            sha = provider["sha256"]
            if sha in result:
                continue
            calls = []
            for name, obj in contracts[sha].get("objects", {}).items():
                for call in obj["calls"]:
                    target, seen, candidates = call["target"], set(), []
                    while target in index and target not in seen:
                        seen.add(target)
                        current, _ = index[target]
                        candidates = [f for f in current["functions"].values() if f["name"].casefold() == call["method"]]
                        if candidates:
                            break
                        target = current["parent"]
                    dispatch = "native" if candidates and all(f["native"] for f in candidates) else "script" if candidates else "unresolved"
                    expected = sorted({len(f["params"]) for f in candidates})
                    calls.append(dict(object=name, **call, dispatch=dispatch, declaring_script=target if candidates else None,
                                      argument_count=len(call["arguments"]), expected_arguments=expected,
                                      arity_mismatch=bool(expected and len(call["arguments"]) not in expected)))
            result[sha] = calls
    return result

def scan(instance, profile, out, cache):
    layout = release(instance, profile)
    scripts, errors, data_paths = providers(layout, out, cache)
    records, vmad_errors = attachments(layout)
    index = object_index(scripts, cache)
    call_rows = call_audit(scripts, cache, index)
    bound = defaultdict(list)
    for record in records.values():
        for attachment in record["scripts"]:
            bound[attachment["name"].casefold()].append({k: record[k] for k in ("key", "plugin", "type", "edid")})
    active_hashes = {rows[-1]["sha256"] for rows in scripts.values()}
    mismatches = [dict(**call, sha256=sha, attached_records=bound[call["object"]])
                  for sha, calls in call_rows.items() if sha in active_hashes for call in calls if call["arity_mismatch"]]
    attachment_file = out / (instance.name + "-attachments.json")
    dump(attachment_file, records)
    conflicts = []
    for name, rows in sorted(scripts.items()):
        if len({r["mod"] for r in rows}) < 2:
            continue
        winner = rows[-1]
        comparisons = []
        for loser in rows[:-1]:
            if "error" in cache[winner["sha256"]] or "error" in cache[loser["sha256"]]:
                comparisons.append(dict(loser=loser, error="PEX parse error"))
            else:
                comparisons.append(dict(loser=loser, equal_code=winner["code_sha256"] == loser["code_sha256"],
                                        diff=compare(cache[winner["sha256"]], cache[loser["sha256"]])))
        source = None
        if winner["kind"] == "loose":
            root = next(root for mod, root in layout["roots"] if mod == winner["mod"])
            for directory in (root / "Scripts/Source", root / "Source/Scripts"):
                path = directory / (Path(name).stem + ".psc")
                if path.is_file():
                    source = relative(path)
                    break
        conflicts.append(dict(script=name, winner=winner, overridden=rows[:-1], comparisons=comparisons,
                              curator_owned=winner["mod"].casefold().startswith("elder souls"), shipped_source=source))
    return dict(instance=relative(instance), profile=profile,
                counts=dict(scripts=len(scripts), providers=sum(map(len, scripts.values())), conflicts=len(conflicts),
                            archives=sum(a["vfs_visible"] for a in layout["archives"]), plugins=len(layout["plugins"]),
                            effective_vmad_records=len(records), pex_errors=sum(any(e["provider"] is rows[-1] for rows in scripts.values()) for e in errors),
                            overridden_pex_errors=sum(not any(e["provider"] is rows[-1] for rows in scripts.values()) for e in errors), vmad_errors=len(vmad_errors)),
                conflicts=conflicts, properties=property_audit(records, index), errors=vmad_errors,
                malformed_inputs=[{**e, "effective": any(e["provider"] is rows[-1] for rows in scripts.values()),
                                   "classification": "likely_defect" if any(e["provider"] is rows[-1] for rows in scripts.values()) else "benign",
                                   "evidence": "A later valid loose PEX replaces this archive copy." if not any(e["provider"] is rows[-1] for rows in scripts.values()) else "The selected PEX cannot be parsed."} for e in errors],
                missing_plugins=layout["missing_plugins"], archives=layout["archives"],
                inactive_archives=layout["inactive_archives"], calls=call_rows, providers=scripts,
                call_mismatches=mismatches, attachments_file=relative(attachment_file)), data_paths




def findings(classic, original, contracts):
    old = original["providers"]
    result = []
    for conflict in classic["conflicts"]:
        baseline = old.get(conflict["script"], [])
        previous = baseline[-1] if baseline else None
        same_winner = previous and previous.get("code_sha256") == conflict["winner"].get("code_sha256")
        previous_codes = {r.get("code_sha256") for r in baseline}
        new_implementation = any(r.get("code_sha256") not in previous_codes and r["mod"] != "Stock Game" for r in conflict["overridden"])
        parity = same_winner and not new_implementation
        changed = [c for c in conflict["comparisons"] if not c.get("equal_code") and "diff" in c]
        losses = [c for c in changed if any(c["diff"][k] for k in ("missing_objects", "missing_functions", "missing_properties", "changed_signatures", "missing_calls"))]
        conflict["baseline"] = "same_winner" if parity else "new_or_changed_conflict"
        if previous and previous.get("code_sha256") and conflict["winner"].get("code_sha256"):
            conflict["baseline_winner"] = previous
            conflict["baseline_diff"] = compare(contracts[conflict["winner"]["sha256"]], contracts[previous["sha256"]])
        conflict["classification"] = "benign" if not changed else "intentional" if parity else "likely_defect" if losses else "benign"
        conflict["evidence"] = "Identical code across all providers." if not changed else "The winning implementation matches 1.5.3 and no new non-stock losing implementation was introduced. The baseline-pinned overrides of runtime Stock Game code are intentional under AGENTS.md's mechanics rule." if parity else "Different compiled implementation; inspect exported sources before treating a contract or call loss as a defect."
        if not parity and changed:
            result.append(dict(kind="script_conflict", script=conflict["script"], classification=conflict["classification"],
                               losses=len(losses), winner=conflict["winner"], evidence=conflict["evidence"]))
    for kind in ("stale", "unset", "missing_scripts"):
        identity = lambda r: (r["script"], r.get("property"), r.get("key"))
        prior = {identity(r): r for r in original["properties"][kind]}
        for row in classic["properties"][kind]:
            existing = identity(row) in prior
            row["baseline"] = "present_in_1.5.3" if existing else "new_in_classic"
            if kind == "stale":
                row["classification"] = "benign"
                consequence = "The VM ignores this serialized property because the loaded script does not declare it. This proves binding noise, not loss of behavior; compare the removed property's consumers before proposing a repair."
            elif kind == "missing_scripts":
                row["classification"] = "likely_defect"
                consequence = "The VM cannot bind this attachment; its events and quest logic cannot run."
            else:
                row["classification"] = "benign"
                consequence = "No attachment initializes this property. PEX defaults, runtime assignments, inherited writes and external setters can be intentional; absence alone does not establish None at runtime."
            if not existing or kind == "missing_scripts":
                result.append(dict(kind=kind, **row, consequence=consequence))
    prior_calls = {(r["object"], r["function"], r["target"], r["method"], r["argument_count"], tuple(r["expected_arguments"]))
                   for r in original.get("call_mismatches", [])}
    for call in classic.get("call_mismatches", []):
        existing = (call["object"], call["function"], call["target"], call["method"], call["argument_count"], tuple(call["expected_arguments"])) in prior_calls
        if not existing or call["attached_records"]:
            result.append(dict(kind="call_signature", script=call["object"], **call,
                               baseline="present_in_1.5.3" if existing else "new_in_classic",
                               classification="likely_defect" if call["attached_records"] else "benign",
                               consequence="The compiled call supplies a different number of arguments from the winning callee's parameter list. Papyrus cannot dispatch it correctly. Unattached callers need a reachability check."))
    return result


def priority_impact(instance, profile, mod, after, order=None):
    """Simulate one left-pane move without editing the profile or any mod."""
    roots = release(instance, profile)["roots"]
    if order is not None:
        by_name = dict(roots)
        if set(order) != set(by_name) or len(order) != len(by_name):
            raise ValueError("Priority snapshot must name every enabled root exactly once")
        roots = [(name, by_name[name]) for name in order]
    moved = next((r for r in roots if r[0] == mod), None)
    if moved is None or not any(r[0] == after for r in roots):
        return dict(mod=mod, after=after, unavailable=True, flips=[])
    proposed = [r for r in roots if r != moved]
    proposed.insert(next(i for i, r in enumerate(proposed) if r[0] == after) + 1, moved)
    flips = []
    for path in sorted(moved[1].rglob("*")):
        if not path.is_file() or path.name.casefold() == "meta.ini" or path.suffix.casefold() == ".mohidden":
            continue
        asset = path.relative_to(moved[1])
        before = [(name, directory / asset) for name, directory in roots if (directory / asset).is_file()][-1]
        final = [(name, directory / asset) for name, directory in proposed if (directory / asset).is_file()][-1]
        if before[0] != final[0]:
            flips.append(dict(asset=asset.as_posix(), before=before[0], after=final[0],
                              before_sha256=digest(before[1].read_bytes()), after_sha256=digest(final[1].read_bytes())))
    return dict(mod=mod, after=after, old_priority=roots.index(moved), new_priority=proposed.index(moved), flips=flips)


def source_diffs(conflicts, exports, out):
    for conflict in conflicts:
        winner = exports.get(conflict["winner"]["sha256"])
        if not winner:
            continue
        comparisons = conflict["comparisons"]
        if conflict.get("baseline_winner"):
            baseline = dict(loser=conflict["baseline_winner"], equal_code=conflict["baseline_winner"].get("code_sha256") == conflict["winner"].get("code_sha256"))
            conflict["baseline_comparison"] = baseline
            comparisons = [*comparisons, baseline]
        for comparison in comparisons:
            loser = exports.get(comparison["loser"]["sha256"])
            if comparison.get("equal_code") or not loser:
                continue
            import difflib
            path = out / "semantic-diffs" / (Path(conflict["script"]).stem + "-" + comparison["loser"]["sha256"][:12] + "-" + conflict["winner"]["sha256"][:12] + ".diff")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(difflib.unified_diff((ROOT / loser).read_text(encoding="utf-8-sig").splitlines(True),
                                                       (ROOT / winner).read_text(encoding="utf-8-sig").splitlines(True),
                                                       fromfile=loser, tofile=winner)), encoding="utf-8")
            comparison["semantic_diff"] = relative(path)


def export_sources(conflicts, data_paths, out, extra_hashes=()):
    wanted = set(extra_hashes)
    for conflict in conflicts:
        if any(not c.get("equal_code") for c in conflict["comparisons"]):
            wanted.add(conflict["winner"]["sha256"])
            wanted.update(c["loser"]["sha256"] for c in conflict["comparisons"] if not c.get("equal_code"))
        if conflict.get("baseline_winner") and conflict["baseline_winner"].get("code_sha256") != conflict["winner"].get("code_sha256"):
            wanted.update([conflict["baseline_winner"]["sha256"], conflict["winner"]["sha256"]])
    exports, errors = {}, []
    tool = local_path("papyrus_export")
    for sha in sorted(wanted):
        path, member = data_paths[sha]
        directory = out / "sources" / sha
        pex_path = directory / (Path(member.replace("\\", "/") if member else path).stem + ".pex")
        source = pex_path.with_suffix(".psc")
        directory.mkdir(parents=True, exist_ok=True)
        if not source.is_file():
            reader = BsaReader(ROOT / path) if member else None
            try:
                pex_path.write_bytes(reader.read(member) if reader else (ROOT / path).read_bytes())
            finally:
                if reader:
                    reader.close()
            completed = subprocess.run([str(tool), str(pex_path), "--psc", str(directory), "--no-debug-line"], capture_output=True)
            (directory / "export.log").write_bytes(completed.stdout + completed.stderr)
            if completed.returncode or not source.is_file():
                errors.append(dict(sha256=sha, provider=path, member=member, exit_code=completed.returncode))
        exports[sha] = relative(source) if source.is_file() else None
        if pex_path.is_file() and not pex_path.with_suffix(".pas").is_file():
            pex_path.with_suffix(".pas").write_text(papyrus.assembly(papyrus.pex(pex_path.read_bytes())), encoding="utf-8")
    return exports, errors


def render(report):
    lines = ["# Script conflict audit", "", "Goal: check whether Classic preserves each script provider's contracts, behavior and serialized properties.", "",
             "Regenerate with `python tools/audit/script_conflicts.py`. Both instances are read-only. Exported sources and inputs remain in `.scratch`.", ""]
    integrity_path = (ROOT / report["contracts_file"]).parent / "export-integrity.json"
    if integrity_path.is_file():
        integrity = json.loads(integrity_path.read_text(encoding="utf-8"))
        lines += ["## Exported-source rebuild integrity", "",
                  f"The separate [function integrity audit](export-integrity.md) compares {integrity['pairs']} installed original/rebuilt PEX pairs.",
                  f"Its function counts are {json.dumps(integrity['statuses'], sort_keys=True)}. Reviewed untouched-function differences are {json.dumps(integrity.get('review_counts', {}), sort_keys=True)}.",
                  "The instruction diffs, not the source export alone, determine whether a rebuild lost code.", ""]
    lines += ["## Coverage", ""]
    for label in ("classic", "original"):
        lines += [f"- {label}: " + ", ".join(f"{k}={v}" for k, v in report[label]["counts"].items()) + "."]
        for malformed in report[label].get("malformed_inputs", []):
            source = malformed["provider"]["path"] + "::" + malformed["provider"].get("member", "")
            state = "effective" if malformed["effective"] else "overridden"
            lines += [f"- {label} has an {state} malformed input `{source}`. {malformed['classification']}. {malformed['evidence']}"]
    if report.get("input_snapshot"):
        lines += [f"Input state comes from `{report['input_snapshot']}`. Classification was rerun without rescanning the instances.", ""]
    lines += ["", "## Findings", "", "The JSON contains every provider, overridden copy, declaration, call site, per-copy loss, and property candidate. Identical 1.5.3 winners are intentional baseline parity, not proof that the old behavior is correct.", "",
              "VMAD script status 3 means inherited then removed. These entries are retained in the attachment inventory but excluded from missing-script and property findings.", "",
              "Declared-but-unset properties are candidates, not asserted runtime None. Native code, inherited code, save state and other scripts can assign them. Events use the Papyrus On-prefix convention because PEX does not encode an event/function distinction.", "",
              "Counts: " + json.dumps(report["finding_counts"], sort_keys=True) + ".", "", "## Top findings", ""]
    for n, finding in enumerate(report.get("top_findings") or report["findings"][:10], 1):
        title = finding.get("title", finding.get("script", ""))
        lines += [f"### {n}. {title}", "", f"{finding['classification']}. " + finding.get("consequence", finding.get("evidence", "")),
                  "", finding.get("fix", "No repair proposed."), ""]
        if "count" in finding:
            lines += [f"The JSON contains {finding['count']} matching findings for this group.", ""]
    impact = report["priority_impact"]
    lines += ["## Death priority simulation", "",
              f"Moving `{impact['mod']}` immediately above `{impact['after']}` changes {len(impact['flips'])} winning loose files.",
              "The JSON lists every flipped path and both input hashes. `--priority-order` replays a saved low-to-high root-name array against the installed files.", "",
              "The pre-fix snapshot is `death-priority-order-before.json`; its observed 23 flips are retained in `death-priority-impact-before.json`.", ""]
    lines += ["", "## Changed Classic conflicts", "", "| Script | Winner | Classification | Missing functions | Missing properties | Missing calls |", "|---|---|---|---:|---:|---:|"]
    for c in report["classic"]["conflicts"]:
        if c["baseline"] == "same_winner":
            continue
        counts = Counter()
        for comparison in c["comparisons"]:
            counts.update({k: len(v) for k, v in comparison.get("diff", {}).items()})
        lines.append(f"| {c['script']} | {c['winner']['mod']} | {c['classification']} | {counts['missing_functions']} | {counts['missing_properties']} | {counts['missing_calls']} |")
    lines += ["", "## Limits", "", "Calls are statically typed from PEX parameters, locals, variables and properties. Dynamic dispatch and string-driven calls are not resolved. Changed instruction hashes require source review; matching APIs and call sets do not prove equal behavior.",
              "", "The configured source exporter omitted the array initialization from SDA MentalModel.InitializeHistory even though the PEX contains 22 instructions. Full `.pas` instruction exports accompany the `.psc` exports. The separate [rebuild integrity audit](export-integrity.md) checks untouched functions in installed list-built scripts and takes precedence over a misleading source export.",
              "", "Same-named archives resolve by MO2 priority before their members load. INI archives precede plugin-associated BSAs, which follow active plugin order. Loose scripts override BSAs regardless of plugin order. Inactive plugin archives are listed separately and do not contribute winning scripts.", "",
              "No gameplay fixes were applied. Proposed repairs must be reviewed and entered in the fix ledger before installation.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, default=MAIN)
    parser.add_argument("--original", type=Path, default=ORIGINAL)
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/conflict-audit")
    parser.add_argument("--skip-export", action="store_true", help="Inventory only; semantic source review remains incomplete")
    parser.add_argument("--priority-order", type=Path, help="Replay a JSON low-to-high enabled-root array for the priority simulation only")
    parser.add_argument("--snapshot", type=Path, help="Reclassify a saved audit JSON; does not reread or claim current instance state")
    args = parser.parse_args()
    args.out = args.out.resolve()
    if not args.out.is_relative_to(ROOT / ".scratch"):
        parser.error("--out must be under .scratch; exported third-party files must not enter the public repository")
    args.out.mkdir(parents=True, exist_ok=True)
    cache_path = args.out / "pex-contracts.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    if args.snapshot:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        classic, original = snapshot["classic"], snapshot["original"]
        paths = {p["sha256"]: (p["path"], p.get("member")) for lane in (classic, original)
                 for copies in lane["providers"].values() for p in copies}
        for lane in (classic, original):
            for conflict in lane["conflicts"]:
                for comparison in conflict["comparisons"]:
                    if "error" not in comparison:
                        comparison["diff"] = compare(cache[conflict["winner"]["sha256"]], cache[comparison["loser"]["sha256"]])
    else:
        classic, paths = scan(args.current.resolve(), args.profile, args.out, cache)
        original, old_paths = scan(args.original.resolve(), args.profile, args.out, cache)
        paths.update(old_paths)
    dump(cache_path, cache)
    rows = findings(classic, original, cache)
    review_path = Path(__file__).with_name("script_conflicts_reviews.json")
    reviews = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
    for review in reviews.get("conflicts", []):
        for conflict in classic["conflicts"]:
            if conflict["script"] == review["script"] and conflict["winner"]["sha256"] == review["winner_sha256"]:
                conflict.update({k: review[k] for k in ("classification", "evidence", "consequence", "fix")})
                for finding in rows:
                    if finding["kind"] == "script_conflict" and finding["script"] == review["script"]:
                        finding.update({k: review[k] for k in ("classification", "evidence", "consequence", "fix")})
    top = []
    for spec in reviews.get("top_findings", []):
        matched = []
        for row in rows:
            if row["kind"] != spec["kind"]:
                continue
            if spec.get("scripts") and row["script"] not in spec["scripts"]:
                continue
            if spec.get("winner_mod") and row.get("winner", {}).get("mod") != spec["winner_mod"]:
                continue
            if spec.get("script_regex") and not re.search(spec["script_regex"], row["script"]):
                continue
            if spec.get("plugin") and row.get("plugin") != spec["plugin"]:
                continue
            if spec.get("method") and row.get("method") != spec["method"]:
                continue
            matched.append(row)
        if matched:
            top.append({**spec, "count": len(matched), "classification": "likely_defect" if any(r["classification"] == "likely_defect" for r in matched) else "benign",
                        "items": [{k: r[k] for k in ("script", "property", "key", "plugin", "baseline") if k in r} for r in matched]})
    priority = {"call_signature": 0, "missing_scripts": 1, "stale": 2, "script_conflict": 3, "unset": 4}
    rows.sort(key=lambda r: (r["classification"] != "likely_defect", priority[r["kind"]], r["script"], r.get("property", "")))
    report = dict(classic=classic, original=original, findings=rows,
                  finding_counts=dict(Counter(r["classification"] for r in rows)),
                  contracts_file=relative(cache_path), exports={}, export_errors=[],
                  input_snapshot=relative(args.snapshot) if args.snapshot else None,
                  priority_impact=priority_impact(args.current.resolve(), args.profile, "Elder Souls - Death", "Relics of Hyrule",
                                                 json.loads(args.priority_order.read_text(encoding="utf-8")) if args.priority_order else None),
                  top_findings=top[:10])
    if not args.skip_export:
        extra = {r["provider"]["sha256"] for r in classic["properties"]["stale"]}
        report["exports"], report["export_errors"] = export_sources(classic["conflicts"] + original["conflicts"], paths, args.out, extra)
        source_diffs(classic["conflicts"] + original["conflicts"], report["exports"], args.out)
    dump(args.out / "scripts.json", report)
    (args.out / "scripts.md").write_text(render(report), encoding="utf-8")
    print(json.dumps({"classic": classic["counts"], "original": original["counts"], "findings": report["finding_counts"], "export_errors": len(report["export_errors"])}))
    return 2 if classic["errors"] or original["errors"] or classic["counts"]["pex_errors"] or original["counts"]["pex_errors"] or classic["missing_plugins"] or original["missing_plugins"] or report["export_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
