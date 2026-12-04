"""Build typed source edits, preserve unowned bytes, and mirror them through the cached merge map."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct

from esp_edit import Plugin


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


BACKUPS = ".scratch/monsters-fix/backups"


def pristine(path: Path, expected: str, backups: Path) -> Path:
    """The pinned input at `path`, or the copy install.py backed up before replacing it with the fix."""
    for candidate in (path, backups / expected / path.name):
        if candidate.is_file() and sha(candidate) == expected:
            return candidate
    raise ValueError(f"Pinned input changed: {path}; expected {expected}")


def identities(plugin: Plugin, name: str) -> dict:
    owners = plugin.masters + [name]
    return {(owners[r.fid >> 24].casefold(), r.fid & 0xFFFFFF): r for r in plugin.records()}


def thread(source: Path, typed: Path, output: Path, changes: list[dict], attenuation: dict, partial: bool = False) -> dict:
    before, edits = Plugin(source), Plugin(typed)
    original = identities(before, source.name)
    edited = identities(edits, typed.name)
    allowed = {}
    for row in changes:
        local, owner = row["record"].split(":", 1)
        allowed[(owner.casefold(), int(local, 16))] = set(row["field"].split(".", 1)[0].split(","))
    if set(edited) != set(allowed):
        raise ValueError(f"Typed edit set differs from the declared ownership: {source}")
    if edits.masters[:len(before.masters)] != before.masters:
        raise ValueError("Typed field bytes use different source master slots")
    changed = []
    for key, tags in allowed.items():
        record, replacement = original[key], edited[key]
        values = {tag.encode(): [v for t, v in replacement.subs if t == tag.encode()] for tag in tags}
        offsets = dict.fromkeys(values, 0)
        if tags == {"BNAM"}:
            old, new = record.get(b"BNAM"), replacement.get(b"BNAM")
            expected_old, expected_new = attenuation[key]
            if (len(old) != 6 or len(new) != 6 or old[:4] != new[:4]
                    or int.from_bytes(old[4:], "little") != expected_old
                    or int.from_bytes(new[4:], "little") != expected_new):
                raise ValueError(f"Audio edit differs from the approved two-byte change: {key}")
        if tags == {"DATA"}:
            old, new = record.get(b"DATA"), replacement.get(b"DATA")
            if old[:100] + old[104:] != new[:100] + new[104:] or new[100:104] != bytes(4):
                raise ValueError(f"Corprus edit changes another DATA field: {key}")
        if tags == {"VMAD"}:
            renamed = {"howlwerewolfsummonwolvesscript": "esmonsterssummoneffect",
                       "witchlightactorscript": "esmonstersnecrophagedeath",
                       "shaderparticlegeometryscript": "esmonstershypnosisparticles"}
            expected = []
            for name, flags, properties in vmad(record.get(b"VMAD"), lambda fid: fid):
                if name == "ogbm_petactorscript":
                    properties = [p for p in properties if p[0] != "sacrifice"]
                expected.append((renamed.get(name, name), flags, properties))
            if sorted(expected) != vmad(replacement.get(b"VMAD"), lambda fid: fid):
                raise ValueError(f"VMAD edit changes another binding: {key}")
        subs = []
        for tag, value in record.subs:
            if tag in values:
                value = values[tag][offsets[tag]]
                offsets[tag] += 1
            subs.append((tag, value))
        if any(offsets[tag] != len(group) for tag, group in values.items()):
            raise ValueError(f"Subrecord multiplicity changed: {key}")
        record.subs, record.dirty = subs, True
        if partial:
            replacement.raw, replacement.subs, replacement.dirty = record.raw, subs, True
        changed.append({"record": key, "tags": sorted(tags)})
    output.parent.mkdir(parents=True, exist_ok=True)
    (edits if partial else before).save(output)
    written = Plugin(output)
    final = identities(written, source.name)
    expected_keys = allowed.keys() if partial else original.keys()
    expected_masters = before.masters + [source.name] if partial else before.masters
    if set(expected_keys) != set(final) or expected_masters != written.masters:
        raise ValueError(f"Record identities or master slots changed: {source}")
    for key, record in original.items():
        if key not in final:
            continue
        if key not in allowed and record.raw != final[key].raw:
            raise ValueError(f"Unowned record bytes changed: {key}")
        if record.subs != final[key].subs:
            raise ValueError(f"Written fields differ from the intended edit: {key}")
    return {"records": len(final), "identities_unchanged": True, "changes": changed}


def vmad(data: bytes, resolve) -> list:
    cursor = 0

    def take(fmt):
        nonlocal cursor
        result = struct.unpack_from("<" + fmt, data, cursor)
        cursor += struct.calcsize("<" + fmt)
        return result[0] if len(result) == 1 else result

    def text():
        nonlocal cursor
        size = take("H")
        result = data[cursor:cursor + size].decode("cp1252")
        cursor += size
        return result

    version, object_format, count = take("HHH")

    def value(kind):
        if kind >= 11:
            return [value(kind - 10) for _ in range(take("I"))]
        if kind == 0:
            return None
        if kind == 1:
            if object_format == 2:
                unused, alias, form = take("HhI")
            else:
                form, alias, unused = take("IhH")
            return resolve(form), alias, unused
        if kind == 2:
            return text()
        if kind in (3, 4, 5):
            return take({3: "i", 4: "f", 5: "B"}[kind])
        raise ValueError(f"Unsupported VMAD value type: {kind}")

    scripts = []
    for _ in range(count):
        name = text()
        flags = take("B") if version >= 4 else 0
        properties = []
        for _ in range(take("H")):
            prop, kind = text(), take("B")
            status = take("B") if version >= 4 else 0
            properties.append((prop.casefold(), kind, status, value(kind)))
        scripts.append((name.casefold(), flags, sorted(properties)))
    if cursor != len(data):
        raise ValueError("Unexpected fragments in an owned non-quest VMAD")
    return sorted(scripts)


def build(lane: Path, work: Path, active: list[Path], run, root: Path, here: Path) -> dict:
    policy = json.loads((here / "record-fixes.json").read_text())
    registry = json.loads((here / "merge-definition.json").read_text())
    definitions = registry["merges"][0]["plugins"]
    source_paths = {row["filename"].casefold(): lane / row["sourcePath"] for row in definitions}
    mapping_root = lane / "mods/Monsters Merged/merge - Monsters Merged"
    mapping = json.loads((mapping_root / "map.json").read_text())
    cache = json.loads((mapping_root / "fidCache.json").read_text())
    expected = json.loads((here / "merge-identities.json").read_text())["merges"]["Monsters Merged"]
    if mapping != expected["map"] or cache != expected["fidCache"]:
        raise ValueError("Installed merge map/cache differs from the committed identity registry")

    def merged_key(identity):
        owner, local = identity.rsplit(":", 1)
        if owner not in mapping:
            return owner.casefold(), int(local, 16)
        target = mapping[owner].get(local.upper())
        if target is None and local.upper() in {v.upper() for v in cache[owner]}:
            target = local
        if target is None:
            raise ValueError(f"No cached merge identity for {identity}")
        return "monsters merged.esp", int(target, 16)

    audio = {r["form"].split(":")[1].upper(): (r["old"], r["new"])
             for r in json.loads((here / "audio.json").read_text())["changes"]}

    def attenuation_values(selected):
        result = {}
        for label, identity in selected.items():
            if label in audio:
                owner, local = identity.rsplit(":", 1)
                result[(owner.casefold(), int(local, 16))] = audio[label]
        return result

    backups = root / BACKUPS
    source_rows = policy["sources"]
    for row in source_rows:
        path = source_paths[row["plugin"].casefold()]
        if path != lane.joinpath(*Path(row["source"]).parts[1:]):
            raise ValueError(f"zMerge reads a different source: {row['plugin']}")
        pristine(path, row["sha256"], backups)
    original_merge = next(path for path in active if path.name.casefold() == "monsters merged.esp")
    merge_target = mapping_root.parent / original_merge.name
    providers = [str(path) for path in active]
    install, source_outputs, reports = [], {}, {}
    keys = {}
    for row in source_rows:
        plugin = row["plugin"]
        target = source_paths[plugin.casefold()]
        path = pristine(target, row["sha256"], backups)
        records = [r for r in policy["records"] if r.get("provider", r["source_key"].split(":")[0]) == plugin]
        selected = {r["label"]: r["source_key"] for r in records}
        keys.update({r["label"]: "Monsters Merged.esp:" + f"{merged_key(r['source_key'])[1]:06X}" for r in records})
        out_name = plugin if row["direct"] else "Monsters Merged - Fixes.esp"
        directory = work / "source-edits" / plugin
        directory.mkdir(parents=True, exist_ok=True)
        typed = directory / "typed" / out_name
        typed.parent.mkdir(exist_ok=True)
        plan = {"input": str(path), "output": str(typed), "report": str(directory / "typed.json"),
                "providers": providers, "audio": str(here / "audio.json"), "keys": selected}
        plan_path = directory / "plan.json"
        plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
        run(["dotnet", "run", "--project", here / "Records", "--", plan_path], directory / "build.log")
        changes = json.loads((directory / "typed.json").read_text())["changes"]
        if row["direct"]:
            output = directory / plugin
            reports[plugin] = thread(path, typed, output, changes, attenuation_values(selected))
            install.append({"target": target.relative_to(lane).as_posix(), "source": output.relative_to(root).as_posix(),
                            "before": row["sha256"], "after": sha(output)})
        else:
            output = work / "merge-input" / out_name
            output.parent.mkdir(exist_ok=True)
            reports[plugin] = thread(path, typed, output, changes, attenuation_values(selected), partial=True)
            reports[plugin]["fixes_input"] = output.relative_to(root).as_posix()
        source_outputs[plugin] = (output, selected)
    directory = work / "merged"
    directory.mkdir(exist_ok=True)
    typed = directory / "typed/Monsters Merged.esp"
    typed.parent.mkdir(exist_ok=True)
    plan = {"input": str(original_merge), "output": str(typed), "report": str(directory / "typed.json"),
            "providers": providers, "audio": str(here / "audio.json"), "keys": keys}
    plan_path = directory / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    run(["dotnet", "run", "--project", here / "Records", "--", plan_path], directory / "build.log")
    changes = json.loads((directory / "typed.json").read_text())["changes"]
    output = directory / "Monsters Merged.esp"
    reports["merged"] = thread(original_merge, typed, output, changes, attenuation_values(keys))
    install.append({"target": merge_target.relative_to(lane).as_posix(), "source": output.relative_to(root).as_posix(),
                    "before": sha(original_merge), "after": sha(output)})
    merged = Plugin(output)
    merged_records = identities(merged, output.name)
    matches = []
    for plugin, (path, selected) in source_outputs.items():
        source = Plugin(path)
        source_records = identities(source, path.name)
        owners = source.masters + [path.name]

        def resolve(form):
            if not form:
                return None
            return merged_key(owners[form >> 24] + ":" + f"{form & 0xFFFFFF:06X}")

        merge_owners = merged.masters + [output.name]
        for row in (r for r in policy["records"] if r.get("provider", r["source_key"].split(":")[0]) == plugin):
            owner, local = row["source_key"].split(":")
            record = source_records[(owner.casefold(), int(local, 16))]
            counterpart = merged_records[merged_key(row["source_key"])]
            tag = row["field"].split(".")[0].encode()
            left, right = [d for t, d in record.subs if t == tag], [d for t, d in counterpart.subs if t == tag]
            if tag == b"VMAD":
                left = vmad(left[0], resolve)
                right = vmad(right[0], lambda fid: None if not fid else (merge_owners[fid >> 24].casefold(), fid & 0xFFFFFF))
            elif tag == b"BNAM":
                left, right = left[0][4:6], right[0][4:6]
            elif tag == b"DATA":
                left, right = left[0][100:104], right[0][100:104]
            if left != right:
                raise ValueError(f"Source/merged field mismatch: {row['source_key']} {row['field']}")
            matches.append(row)
    plan.update(output=str(output), auditOnly=True, report=str(directory / "references.json"))
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    run(["dotnet", "run", "--project", here / "Records", "--", plan_path], directory / "audit.log")
    report = {"changes": changes, "sources": reports, "source_merged_matches": matches,
              "referenceAudit": json.loads((directory / "references.json").read_text())["referenceAudit"], "install": install}
    (work / "install-plan.json").write_text(json.dumps(install, indent=2), encoding="utf-8")
    (work / "records.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
