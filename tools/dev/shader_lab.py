"""Build colour-only Ghost and Ward copies and staged dev-only INIs. Never installs or launches."""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import mmap
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Group, Plugin, Record

NAME = "ES Shader Lab (dev).esp"
MOD = "ES Shader Lab (dev)"
INI_MOD = "ES Shader Lab INI (dev)"
IMPLICIT = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
SOURCES = {0x3B6CB: "Ghost", 0x1C858: "Ward"}
PORTAL = "GrimmerReaper.esp:29F27E"
# Serialized DATA layout, not the pointer-aligned CommonLib runtime structure.
# TES5Edit Core/wbDefinitionsTES5.pas, EFSH definition. Each entry occupies four bytes.
LAYOUT = """
x Unknown
u Membrane source blend
u Membrane blend operation
u Membrane Z test
c Fill colour key 1
f Fill alpha fade in time
f Fill full alpha time
f Fill alpha fade out time
f Fill persistent alpha ratio
f Fill alpha pulse amplitude
f Fill alpha pulse frequency
f Fill texture animation U
f Fill texture animation V
f Edge falloff
c Edge effect colour
f Edge alpha fade in time
f Edge full alpha time
f Edge alpha fade out time
f Edge persistent alpha ratio
f Edge alpha pulse amplitude
f Edge alpha pulse frequency
f Fill full alpha ratio
f Edge full alpha ratio
u Membrane destination blend
u Particle source blend
u Particle blend operation
u Particle Z test
u Particle destination blend
f Particle birth ramp up time
f Particle full birth time
f Particle birth ramp down time
f Particle full birth ratio
f Particle persistent count
f Particle lifetime
f Particle lifetime variance
f Particle initial speed along normal
f Particle acceleration along normal
f Particle initial velocity X
f Particle initial velocity Y
f Particle initial velocity Z
f Particle acceleration X
f Particle acceleration Y
f Particle acceleration Z
f Particle scale key 1
f Particle scale key 2
f Particle scale key 1 time
f Particle scale key 2 time
c Particle colour key 1
c Particle colour key 2
c Particle colour key 3
f Particle colour key 1 alpha
f Particle colour key 2 alpha
f Particle colour key 3 alpha
f Particle colour key 1 time
f Particle colour key 2 time
f Particle colour key 3 time
f Particle normal speed variance
f Particle initial rotation
f Particle initial rotation variance
f Particle rotation speed
f Particle rotation speed variance
r Addon models
f Holes start time
f Holes end time
f Holes start value
f Holes end value
f Holes edge width
c Holes edge colour
f Explosion wind speed
u Texture count U
u Texture count V
f Addon fade in time
f Addon fade out time
f Addon scale start
f Addon scale end
f Addon scale in time
f Addon scale out time
r Ambient sound
c Fill colour key 2
c Fill colour key 3
f Fill colour key 1 scale
f Fill colour key 2 scale
f Fill colour key 3 scale
f Fill colour key 1 time
f Fill colour key 2 time
f Fill colour key 3 time
f Colour scale
f Birth position offset
f Birth position offset variance
u Particle animated start frame
u Particle animated start frame variation
u Particle animated end frame
u Particle animated loop start frame
u Particle animated loop start variation
u Particle animated frame count
u Particle animated frame count variation
u Flags
f Fill texture scale U
f Fill texture scale V
u Scene graph emit depth limit
"""
FIELDS = [(i * 4, *line.split(" ", 1)) for i, line in enumerate(LAYOUT.strip().splitlines())]
COLOURS = [offset for offset, kind, _ in FIELDS if kind == "c"]


def shader_records(path: Path):
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        size = struct.unpack_from("<I", data, 4)[0]
        header = Record(data[:24 + size])
        masters = [s.rstrip(b"\0").decode("cp1252") for tag, s in header.subs if tag == b"MAST"]
        names = masters + [path.name]
        offset = 24 + size
        while offset < len(data):
            tag = data[offset:offset + 4]
            size = struct.unpack_from("<I", data, offset + 4)[0]
            if tag == b"GRUP":
                if data[offset + 8:offset + 12] == b"EFSH":
                    pos = offset + 24
                    while pos < offset + size:
                        length = struct.unpack_from("<I", data, pos + 4)[0]
                        fid = struct.unpack_from("<I", data, pos + 12)[0]
                        if (fid & 0xFFFFFF) in SOURCES and names[fid >> 24].casefold() == "skyrim.esm":
                            yield fid & 0xFFFFFF, masters, Record(data[pos:pos + 24 + length])
                        pos += 24 + length
                offset += size
            else:
                offset += 24 + size


def winning_shaders(game: Path, profile: Path):
    active = {line[1:].strip().casefold() for line in (profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")}
    implicit = IMPLICIT.copy()
    ccc = game / "Skyrim.ccc"
    if ccc.exists():
        implicit += [line.strip() for line in ccc.read_text(encoding="utf-8-sig").splitlines() if line.strip() and not line.startswith("#")]
    active.update(name.casefold() for name in implicit)
    ordered = implicit + [line.strip() for line in (profile / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines() if line.strip() and not line.startswith("#")]
    ordered += [line[1:].strip() for line in (profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")]
    checked, seen, winners = [], set(), {}
    chains = {local: [] for local in SOURCES}
    for name in ordered:
        key = name.casefold()
        if key not in active or key in seen:
            continue
        seen.add(key)
        path = game / "Data" / name
        checked.append(name)
        for local, masters, record in shader_records(path):
            chains[local].append({"plugin": name, "path": str(path), "record_sha256": hashlib.sha256(record.raw).hexdigest()})
            winners[local] = masters, record
    if winners.keys() != SOURCES.keys():
        raise ValueError("Missing winning Ghost or Ward EFSH")
    return winners, {"checked_plugins": checked, "override_chains": chains}


def new_record(tag: bytes, fid: int, flags: int, subs):
    record = Record(tag + struct.pack("<III IHH", 0, flags, fid, 0, 44, 0))
    record.subs = subs
    record.dirty = True
    return record


def recolour(data: bytes, rgb: list[int]) -> bytes:
    result = bytearray(data)
    for offset in COLOURS:
        if offset >= len(data):
            continue
        strength = max(data[offset:offset + 3])
        result[offset:offset + 3] = bytes((channel * strength + 127) // 255 for channel in rgb)
    return bytes(result)


def decode(data: bytes):
    if len(data) not in {308, 400}:
        raise ValueError(f"Unsupported EFSH DATA length {len(data)}; expected legacy 308 or full 400 bytes")
    fields = []
    for offset, kind, label in FIELDS:
        if offset >= len(data):
            fields.append({"offset": f"0x{offset:03X}", "name": label, "kind": kind, "value": None, "serialized": False})
            continue
        raw = data[offset:offset + 4]
        value = list(raw) if kind == "c" else raw.hex() if kind == "x" else struct.unpack("<f" if kind == "f" else "<I", raw)[0]
        fields.append({"offset": f"0x{offset:03X}", "name": label, "kind": kind, "value": value})
    return fields


def build(args):
    palettes = json.loads(args.palettes.read_text(encoding="utf-8"))
    if len(palettes) != 4:
        raise ValueError("The lab needs four palettes for the four native review slots")
    names, doors = set(), set()
    for palette in palettes:
        name, rgb, door = palette["name"], palette["rgb"], palette["door"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or name.casefold() in names:
            raise ValueError(f"Invalid or repeated palette name: {name}")
        if len(rgb) != 3 or any(type(channel) is not int or not 0 <= channel <= 255 for channel in rgb):
            raise ValueError(f"RGB must contain three byte integers: {name}")
        if not re.fullmatch(r"[^:\r\n]+\.(?:esm|esp|esl):[0-9A-Fa-f]{1,6}", door, re.IGNORECASE) or door.casefold() in doors:
            raise ValueError(f"Invalid or repeated door: {door}")
        names.add(name.casefold())
        doors.add(door.casefold())
    winners, provenance = winning_shaders(args.game, args.profile)
    layouts = [masters + [provenance["override_chains"][local][-1]["plugin"]] for local, (masters, _) in winners.items()]
    if any(layout != layouts[0] for layout in layouts):
        raise ValueError("Winning shaders have different master layouts; cannot preserve all non-colour bytes")
    masters = layouts[0]
    output = args.out / "mods" / MOD / NAME
    output.parent.mkdir(parents=True, exist_ok=True)
    records, table, source_dump = [], [], {}
    for source_id, family in SOURCES.items():
        source_masters, source = winners[source_id]
        if source.type != "EFSH" or source.flags & (0x20 | 0x1000):
            raise ValueError("Winning source is deleted, ignored, or not an EFSH")
        data = source.get(b"DATA")
        fields = decode(data)
        for palette in palettes:
            local = 0x800 + len(records)
            colour_data = recolour(data, palette["rgb"])
            clone = Record(source.raw[:12] + struct.pack("<I", len(masters) << 24 | local) + source.raw[16:])
            clone.set(b"EDID", f"ESShaderLab{family}{palette['name']}".encode() + b"\0")
            clone.set(b"DATA", colour_data)
            records.append(clone)
            table.append({**palette, "source": family, "local_id": f"{local:06X}", "form": f"{NAME}:{local:06X}", "edid": clone.text(b"EDID"), "colours": [field for field in decode(colour_data) if field["kind"] == "c"]})
        args.out.joinpath(f"source-{family}.bin").write_bytes(source.raw)
        source_dump[family] = {"origin": f"Skyrim.esm:{source_id:06X}", "override_chain": provenance["override_chains"][source_id], "edid": source.text(b"EDID"), "masters": source_masters, "flags": source.flags, "header_hex": source.raw[:24].hex(), "subrecords": [{"tag": tag.decode(), "hex": value.hex(), "text": value.rstrip(b"\0").decode("cp1252") if tag != b"DATA" else None} for tag, value in source.subs], "fields": fields}
    header_subs = [(b"HEDR", struct.pack("<fII", 1.7, len(records) + 1, 0x800 + len(records))), (b"CNAM", b"Elder Souls dev shader lab\0")]
    for master in masters:
        header_subs.extend([(b"MAST", master.encode("cp1252") + b"\0"), (b"DATA", bytes(8))])
    header = new_record(b"TES4", 0, 0x200, header_subs)
    group = Group(b"GRUP" + struct.pack("<I", 24) + b"EFSH" + bytes(12), records)
    output.write_bytes(header.to_bytes() + group.to_bytes())

    parsed = Plugin(output)
    actual = list(parsed.records())
    if parsed.header.flags != 0x200 or parsed.masters != masters or len(actual) != len(records):
        raise AssertionError("Read-back header or record count differs")
    allowed = {offset + channel for offset in COLOURS for channel in range(3)}
    for index, record in enumerate(actual):
        source = winners[list(SOURCES)[index // len(palettes)]][1]
        data = source.get(b"DATA")
        if record.type != "EFSH" or record.fid != (len(masters) << 24 | (0x800 + index)) or record.flags != source.flags:
            raise AssertionError("Read-back record identity differs")
        if record.subs != records[index].subs or record.raw[8:12] + record.raw[16:24] != source.raw[8:12] + source.raw[16:24]:
            raise AssertionError("Read-back subrecords or preserved record header differ")
        changed = {i for i, (left, right) in enumerate(zip(data, record.get(b"DATA"))) if left != right}
        if not changed <= allowed or recolour(data, palettes[index % len(palettes)]["rgb"]) != record.get(b"DATA"):
            raise AssertionError("Non-colour DATA byte changed")
        for (tag, value), (source_tag, original) in zip(record.subs, source.subs):
            if tag != source_tag or tag not in {b"EDID", b"DATA"} and value != original:
                raise AssertionError("Non-colour subrecord changed")

    ini_bytes = args.ini_source.read_bytes()
    ini_output = args.out / "mods" / INI_MOD / "SKSE/Plugins/ElderSoulsDeath.ini"
    ini_output.parent.mkdir(parents=True, exist_ok=True)
    config = configparser.ConfigParser(delimiters=("=",), interpolation=None)
    config.optionxform = str
    config.read_string(ini_bytes.decode("utf-8-sig"))
    if not config.has_section("EntryShaderOverrides"):
        config.add_section("EntryShaderOverrides")
    if not config.has_section("EntryShaders"):
        config.add_section("EntryShaders")
    selected = {row["door"]: row["form"] for row in table if row["source"] == "Ghost"}
    for reference, form in selected.items():
        for key in list(config["EntryShaderOverrides"]):
            if key.casefold() == reference.casefold():
                config.remove_option("EntryShaderOverrides", key)
        config.set("EntryShaderOverrides", reference, form)
    for key in list(config["EntryShaderOverrides"]):
        if key.casefold() == PORTAL.casefold():
            config.remove_option("EntryShaderOverrides", key)
    slots = dict(zip(("Door", "Portal", "Book", "Precursor"), (row["form"] for row in table if row["source"] == "Ward")))
    for key, form in slots.items():
        config.set("EntryShaders", key, form)
    with ini_output.open("w", encoding="utf-8", newline="\n") as stream:
        config.write(stream, space_around_delimiters=False)
    check = configparser.ConfigParser(delimiters=("=",), interpolation=None)
    check.optionxform = str
    check.read(ini_output, encoding="utf-8")
    if dict(check["EntryShaderOverrides"]) != dict(config["EntryShaderOverrides"]) or dict(check["EntryShaders"]) != dict(config["EntryShaders"]):
        raise AssertionError("Read-back INI shader settings differ")
    for mod in (MOD, INI_MOD):
        (args.out / "mods" / mod / "meta.ini").write_text("[General]\ngameName=SkyrimSE\nmodid=0\nversion=0\nnotes=Dev-only shader comparison. Never enable in 1. Elder Souls.\n", encoding="utf-8")
    args.out.joinpath("record-dump.json").write_text(json.dumps({"checked_plugins": provenance["checked_plugins"], "sources": source_dump}, indent=2) + "\n", encoding="utf-8")
    result = {"plugin": str(output), "sha256": hashlib.sha256(output.read_bytes()).hexdigest(), "masters": masters, "esl_flag": True, "records": table, "ini_source": str(args.ini_source), "ini_source_sha256": hashlib.sha256(ini_bytes).hexdigest(), "ini_override": str(ini_output), "review_slots": slots, "portal": PORTAL, "read_back": "PASS: only EFSH RGB bytes differ, apart from new FormIDs and EDIDs; record headers, alpha, times, flags, textures and all other payload bytes match their winning source", "installed": False, "launched": False}
    args.out.joinpath("build.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, default=ROOT / "lanes/flat/Game")
    parser.add_argument("--profile", type=Path, default=ROOT / "lanes/flat/Profile")
    parser.add_argument("--palettes", type=Path, default=ROOT / ".scratch/shader-lab/palettes.json")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/shader-lab")
    parser.add_argument("--ini-source", type=Path)
    args = parser.parse_args()
    args.ini_source = args.ini_source or args.game / "Data/SKSE/Plugins/ElderSoulsDeath.ini"
    build(args)


if __name__ == "__main__":
    main()
