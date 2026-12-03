"""Audit authored child faces against the audited winning child loader, without editing the lane."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from esp_edit import Plugin, Record
from paths import DOWNLOADS, ROOT, SEVENZIP
from wjlib import BsaReader

STATE = ROOT / ".scratch/facegen"
FACE_TAGS = {b"RNAM", b"PNAM", b"HCLF", b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIRS"}
REF_TAGS = {b"RNAM", b"PNAM", b"HCLF", b"FTST"}


def read_plugin(path):
    plugin = Plugin(path)
    plugin.path = path
    return plugin


def identity(plugin, value):
    return (plugin.masters + [plugin.path.name])[value >> 24].casefold(), value & 0xFFFFFF


def vanilla_headparts():
    path = STATE / "input-data/Skyrim.esm"
    with path.open("rb") as stream:
        while header := stream.read(24):
            size = struct.unpack_from("<I", header, 4)[0]
            if header[:4] == b"GRUP" and header[8:12] == b"HDPT":
                end = stream.tell() + size - 24
                records = {}
                while stream.tell() < end:
                    raw = stream.read(24)
                    record = Record(raw + stream.read(struct.unpack_from("<I", raw, 4)[0]))
                    records[("skyrim.esm", record.fid & 0xFFFFFF)] = record
                return records
            stream.seek(size - 24 if header[:4] == b"GRUP" else size, 1)
    raise ValueError("Skyrim HDPT group not found")


def signature(plugin, record, definitions):
    result = []
    for tag, value in record.subs:
        if tag not in FACE_TAGS:
            continue
        if tag in REF_TAGS:
            key = identity(plugin, int.from_bytes(value, "little"))
            definition = definitions.get(key)
            if definition and definition.type == "HDPT":
                value = (definition.text(b"EDID"), definition.text(b"MODL"),
                         (definition.get(b"DATA") or b"").hex(), (definition.get(b"NAM0") or b"").hex())
            else:
                value = key
        elif tag in {b"QNAM", b"NAM9"}:
            value = struct.unpack("<" + "f" * (len(value) // 4), value)
        else:
            value = value.hex()
        result.append((tag.decode(), value))
    return result


def differences(left, right):
    if len(left) != len(right):
        return ["appearance field count"]
    changes = []
    for (lt, lv), (rt, rv) in zip(left, right):
        if lt != rt:
            changes.append(f"field order {lt}/{rt}")
        elif lt in {"QNAM", "NAM9"}:
            if len(lv) != len(rv) or any(abs(a - b) > 0.000001 for a, b in zip(lv, rv)):
                changes.append(lt)
        elif lv != rv:
            changes.append(lt)
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=STATE / "children-decisions.json")
    args = parser.parse_args()
    for prefix, label in (("BeyondReach2019SSE", "beyond"), ("VIGILANT SE v162", "vigilant"), ("Unslaad SE v250", "unslaad")):
        folder = STATE / "child-sources" / label
        if not (folder / ".archive-extracted").exists():
            quest_archive = next(DOWNLOADS.glob(prefix + "*.7z"))
            subprocess.run([str(SEVENZIP), "x", "-y", "-r", f"-o{folder}", str(quest_archive), "*.esm", "*.bsa"], check=True, capture_output=True)
            (folder / ".archive-extracted").write_text(quest_archive.name, encoding="utf-8")
    source = STATE / "child-sources/simple"
    archive = next(DOWNLOADS.glob("Simple Children Main - FOMOD-*.zip"))
    with zipfile.ZipFile(archive) as z:
        z.extractall(source)
    base = read_plugin(source / "00Main/SimpleChildren.esp")
    original = read_plugin(source / "05USSEP/FacegenForKids.esp")
    winner = read_plugin(STATE / "audited/FaceGenChildren.esp")
    defs = vanilla_headparts()
    defs.update({identity(base, r.fid): r for r in base.records()})
    winning_defs = {identity(winner, r.fid): r for r in winner.records()}
    originals = {identity(original, r.fid): r for r in original.records() if r.type == "NPC_"}
    winning_npcs = {identity(winner, r.fid): r for r in winner.records() if r.type == "NPC_"}
    targets = json.loads((STATE / "FaceGenChildren-targets.json").read_text())
    decisions = []
    trait_file = STATE / "trait-template-chains.json"
    traits = {r["npc"]: r["target"] for r in json.loads(trait_file.read_text())} if trait_file.exists() else {}
    for target in targets:
        key = target["plugin"].casefold(), int(target["formId"], 16)
        final = winning_npcs[key]
        row = {**target, "decision": "generate", "reason": "No matching authored pair established"}
        if target["key"] in traits:
            row.update(decision="inherited", reason="Use Traits resolves appearance and FaceGen through its template", template=traits[target["key"]])
            decisions.append(row)
            continue
        if key in originals:
            changes = differences(signature(original, originals[key], defs), signature(winner, final, winning_defs))
            files = {}
            for kind in ("nif", "dds"):
                candidate = source / "00Main" / target[kind]
                if candidate.is_file():
                    files[kind] = {"path": candidate.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(candidate.read_bytes()).hexdigest()}
            if not changes and len(files) == 2:
                row.update(decision="keep", reason="Authored Simple Children pair matches winning headparts, race, morphs and tint layers; float serialization tolerance 0.000001", files=files)
            else:
                row.update(reason="Simple Children mismatch or missing pair", differences=changes, files=files)
        else:
            label = {"arnima.esm": "beyond", "vigilant.esm": "vigilant", "unslaad.esm": "unslaad"}[key[0]]
            folder = STATE / "child-sources" / label
            candidates = [p for p in folder.rglob(target["plugin"]) if p.is_file() and "Japanese" not in str(p)]
            if not candidates:
                raise ValueError(f"Extract original {target['plugin']} into {folder} first")
            quest = read_plugin(candidates[0])
            npc = next(r for r in quest.records() if r.type == "NPC_" and identity(quest, r.fid) == key)
            quest_defs = {identity(quest, r.fid): r for r in quest.records()}
            changes = differences(signature(quest, npc, quest_defs), signature(winner, final, winning_defs))
            row["differences"] = changes
            providers = {}
            for bsa in folder.rglob("*.bsa"):
                reader = BsaReader(bsa)
                try:
                    for kind in ("nif", "dds"):
                        if target[kind].replace("/", "\\").casefold() in reader.files:
                            providers[kind] = bsa
                finally:
                    reader.close()
            if not changes and len(providers) == 2:
                files = {}
                for kind, bsa in providers.items():
                    reader = BsaReader(bsa)
                    try:
                        data = reader.read(target[kind])
                    finally:
                        reader.close()
                    dest = STATE / "child-kept" / target[kind]
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
                    files[kind] = {"path": dest.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(data).hexdigest()}
                row.update(decision="keep", reason="Original quest NPC appearance matches winning fields; authored BSA pair retained loose", files=files, archives=[p.relative_to(ROOT).as_posix() for p in providers.values()])
            else:
                row.update(reason="Original quest NPC differs from winning appearance" if changes else "No complete authored pair in installed source BSA", sourcePlugin=candidates[0].relative_to(ROOT).as_posix())
        decisions.append(row)
    args.output.write_text(json.dumps({"sourceArchive": archive.name, "children": decisions}, indent=2) + "\n")
    print(json.dumps({"keep": [r["key"] for r in decisions if r["decision"] == "keep"], "generate": [r["key"] for r in decisions if r["decision"] == "generate"]}, indent=2))


if __name__ == "__main__":
    main()
