"""Add the Draugr armor race to the Winter King's body addon.

ogcd_DraugrRace uses Skyrim.esm:000D53 as its armor race. The stalhrim body
addon lists only the custom race, so an armor-race read draws no body. The
alive frame is the hammer alone. Build an inactive merge-input override of the
source addon and mirror the additional race into the shipped merge through its
existing map.json. The original source plugin stays unchanged.
"""
from __future__ import annotations
import argparse

import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT))
from paths import MO2  # noqa: E402
from tools.fix.dragon_disarm import field, group, record, subrecords, zstr

SOURCE = MO2 / "mods/Briraka's Draugr Overhaul - Cannibal Draugr Patch/optional/BriDraugrOverhaul - Cannibal Draugr Patch.esp"
MERGE = MO2 / "mods/Monsters Merged/Monsters Merged.esp"
SOURCE_FORM = 0x000800
MERGE_FORM = 0x003141
RACE = 0x0000D53
INSERT = b"MODL" + struct.pack("<HI", 4, RACE)
PATCH_NAME = "Elder Souls - Winter King Body"
PLUGIN = PATCH_NAME + ".esp"
OUT = ROOT / ".scratch/winter-king-body"
ADDON_EDID = b"ogcd_BriDODraugrBodyStalhrimAA\0"
SOURCE_BODY_SHA256 = "0d13610b75b28861cc3ac43f0b5cd715ff7f66618d55d9dddbc4f75675e426a3"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def masters(data: bytes) -> list[str]:
    size = struct.unpack_from("<I", data, 4)[0]
    body, cursor, found = data[24:24 + size], 0, []
    while cursor + 6 <= len(body):
        tag = body[cursor:cursor + 4]
        length = struct.unpack_from("<H", body, cursor + 4)[0]
        cursor += 6
        payload = body[cursor:cursor + length]
        cursor += length
        if tag == b"MAST":
            found.append(payload.split(b"\0", 1)[0].decode("cp1252"))
    return found


def raw_form(data: bytes, local: int) -> int:
    return (len(masters(data)) << 24) | local


def add_race(data: bytes, local: int) -> bytes:
    target = raw_form(data, local)
    position, groups = 0, []
    while position + 24 <= len(data):
        groups = [start for start in groups if start + struct.unpack_from("<I", data, start + 4)[0] > position]
        tag = data[position:position + 4]
        size = struct.unpack_from("<I", data, position + 4)[0]
        if tag == b"GRUP":
            groups.append(position)
            position += 24
            continue
        form_id = struct.unpack_from("<I", data, position + 12)[0]
        if tag == b"ARMA" and form_id == target:
            return insert(data, position, size, groups)
        position += 24 + size
    raise ValueError(f"addon {local:#06x} is missing")


def insert(data: bytes, start: int, size: int, groups: list[int]) -> bytes:
    flags = struct.unpack_from("<I", data, start + 8)[0]
    if flags & 0x00040000:
        raise ValueError("addon is compressed")
    body = data[start + 24:start + 24 + size]
    fields = list(subrecords(body))
    if (b"EDID", ADDON_EDID) not in fields:
        raise ValueError("Winter King addon EditorID changed")
    if any(tag in (b"RNAM", b"MODL") and payload == struct.pack("<I", RACE) for tag, payload in fields):
        return data
    if not any(tag == b"RNAM" and len(payload) == 4 for tag, payload in fields):
        raise ValueError("addon has no race")
    cursor = 0
    for tag, payload in fields:
        if tag in (b"SNDD", b"ONAM"):
            break
        cursor += 6 + len(payload)
    point = start + 24 + cursor
    patched = data[:point] + INSERT + data[point:]
    patched = add_size(patched, start, len(INSERT))
    for group_start in groups:
        patched = add_size(patched, group_start, len(INSERT))
    return patched


def add_size(data: bytes, start: int, extra: int) -> bytes:
    size = struct.unpack_from("<I", data, start + 4)[0] + extra
    return data[:start + 4] + struct.pack("<I", size) + data[start + 8:]


def races(data: bytes, local: int) -> list[int]:
    target = raw_form(data, local)
    position = 0
    while position + 24 <= len(data):
        tag = data[position:position + 4]
        size = struct.unpack_from("<I", data, position + 4)[0]
        if tag == b"GRUP":
            position += 24
            continue
        form_id = struct.unpack_from("<I", data, position + 12)[0]
        if tag == b"ARMA" and form_id == target:
            body, cursor, found = data[position + 24:position + 24 + size], 0, []
            while cursor + 6 <= len(body):
                field = body[cursor:cursor + 4]
                length = struct.unpack_from("<H", body, cursor + 4)[0]
                cursor += 6
                payload = body[cursor:cursor + length]
                cursor += length
                if field in (b"RNAM", b"MODL") and length == 4:
                    found.append(struct.unpack("<I", payload)[0])
            return found
        position += 24 + size
    raise ValueError(f"addon {local:#06x} is missing")


def addon_record(data: bytes, local: int) -> bytes:
    target = raw_form(data, local)
    position = 0
    while position + 24 <= len(data):
        tag = data[position:position + 4]
        size = struct.unpack_from("<I", data, position + 4)[0]
        if tag == b"GRUP":
            position += 24
            continue
        if tag == b"ARMA" and struct.unpack_from("<I", data, position + 12)[0] == target:
            return data[position:position + 24 + size]
        position += 24 + size
    raise ValueError("Winter King addon is missing")


def build() -> dict:
    mapping_path = MERGE.parent / "merge - Monsters Merged/map.json"
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    if mapping.get(SOURCE.name, {}).get(f"{SOURCE_FORM:06X}") != f"{MERGE_FORM:06X}":
        raise ValueError("Winter King source-to-merged identity changed")
    original = SOURCE.read_bytes()
    source = add_race(original, SOURCE_FORM)
    source_record = addon_record(original, SOURCE_FORM)
    if sha256(source_record[24:]) != SOURCE_BODY_SHA256:
        raise ValueError("Winter King source addon changed")
    merge = add_race(MERGE.read_bytes(), MERGE_FORM)
    if RACE not in races(source, SOURCE_FORM) or RACE not in races(merge, MERGE_FORM):
        raise ValueError("armor race was not added")
    header = field(b"HEDR", struct.pack("<fII", 1.7, 2, 0x800))
    for name in [*masters(original), SOURCE.name]:
        header += field(b"MAST", zstr(name)) + field(b"DATA", bytes(8))
    patch = record(b"TES4", 0, header) + group(b"ARMA", addon_record(source, SOURCE_FORM))
    destination = OUT / "mod/optional" / PLUGIN
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(patch)
    (OUT / "merge.esp").write_bytes(merge)
    report = {"patch": sha256(patch), "merge": sha256(merge), "race": f"Skyrim.esm:{RACE:06X}",
              "map_sha256": sha256(mapping_path.read_bytes()), "source_form": f"{SOURCE_FORM:06X}",
              "merged_form": f"{MERGE_FORM:06X}", "source_unchanged": sha256(original)}
    (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def record_receipt(expected: str) -> None:
    from tools.fix.monsters import install as monsters_install

    if monsters_install.sha(MERGE) != expected:
        raise ValueError("Installed Winter King merge differs from its verified output")
    written = monsters_install.installed()
    written[monsters_install.MERGED] = expected
    monsters_install.INSTALLED.write_text(json.dumps(written, indent=2), encoding="utf-8")


def install_merge(who: str) -> None:
    sys.path.insert(0, str(ROOT / "tools/dev"))
    from lane import require_claim, slot_processes

    require_claim(MO2, who)
    from tools.fix.monsters import install as monsters_install
    monsters_install.merged_input(MO2)
    if slot_processes(MO2):
        raise ValueError("Close Skyrim and MO2 in the MO2 slot before installing")
    report = build()
    installed_patch = MO2 / "mods" / PATCH_NAME / "optional" / PLUGIN
    if not installed_patch.is_file() or sha256(installed_patch.read_bytes()) != report["patch"]:
        raise ValueError(f"Install {PATCH_NAME} through tools/upgrade/apply.py before --apply")
    registry = ROOT / "tools/fix/monsters/merge-definition.json"
    definition = next(row for row in json.loads(registry.read_text(encoding="utf-8"))["merges"] if row["filename"] == MERGE.name)
    merge_config = MERGE.parent / "merge - Monsters Merged/merge.json"
    config = json.loads(merge_config.read_text(encoding="utf-8"))
    order = [name for name in config["loadOrder"] if name != PLUGIN]
    order.insert(order.index(SOURCE.name) + 1, PLUGIN)
    plugins = [row for row in config["plugins"] if row["filename"] != PLUGIN]
    patch_input = next(row for row in definition["plugins"] if row["filename"] == PLUGIN)
    source_index = next(index for index, row in enumerate(plugins) if row["filename"] == SOURCE.name)
    plugins.insert(source_index + 1, {key: value for key, value in patch_input.items() if key != "sourcePath"})
    config["loadOrder"], config["plugins"] = order, plugins
    for destination, payload in ((MERGE, (OUT / "merge.esp").read_bytes()),
                                 (merge_config, (json.dumps(config, indent=2) + "\n").encode("utf-8"))):
        pending = destination.with_suffix(destination.suffix + ".tmp")
        try:
            pending.write_bytes(payload)
            pending.replace(destination)
        finally:
            pending.unlink(missing_ok=True)
    record_receipt(report["merge"])
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="mirror the staged ARMA into the merge and register its input")
    parser.add_argument("--who", default="", help="owner of the held MO2 slot")
    args = parser.parse_args()
    if args.apply:
        if not args.who:
            parser.error("--apply requires --who")
        install_merge(args.who)
    else:
        print(json.dumps(build(), indent=2))
