"""Point Diverse Dragons' aimed Disarm spell at the list's dragon Disarm effect.

ogdd_VoiceDisarm is a voice spell with aimed delivery. Its only effect is
Skyrim.esm:0CD089, the player Disarm effect. Forceful Tongue wins that effect
and leaves it with self delivery and no projectile. Combat range lookup then
returns null, and SkyrimSE.exe+0855C4E reads [null+0xC8].

Skyrim.esm:016CF3 is the effect vanilla dragon Disarm uses. The General Patch
already wins it with an aimed projectile and ESDisarmScript. That is the same
shape in 1.5.3. One effect id change makes the Zephyr shout use it.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2

SOURCE = MO2 / "mods/Diverse Dragons Collection/DiverseDragonsCollectionSE.esp"
OUT = ROOT / ".scratch/dragon-disarm/mod"
PLUGIN = "Elder Souls - Dragon Disarm.esp"
SPELL_LOCAL = 0x051896
SPELL_FORM = 0x04051896
OLD_EFFECT = 0x000CD089
NEW_EFFECT = 0x00016CF3
BODY_SHA256 = "67fc9548840f0bbe46b49492d80a3ff6d2cb56517fe638cb9ddcd9eb7067c18d"
MASTERS = (
    "Skyrim.esm",
    "Update.esm",
    "Dawnguard.esm",
    "Dragonborn.esm",
    "DiverseDragonsCollectionSE.esp",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def subrecords(buf: bytes):
    cursor = 0
    wide = None
    while cursor + 6 <= len(buf):
        tag = buf[cursor:cursor + 4]
        size = struct.unpack_from("<H", buf, cursor + 4)[0]
        cursor += 6
        if tag == b"XXXX":
            wide = struct.unpack_from("<I", buf, cursor)[0]
            cursor += size
            continue
        if wide is not None:
            size, wide = wide, None
        yield tag, buf[cursor:cursor + size]
        cursor += size


def field(tag: bytes, payload: bytes) -> bytes:
    return tag + struct.pack("<H", len(payload)) + payload


def zstr(text: str) -> bytes:
    return text.encode("cp1252") + b"\0"


def record(tag: bytes, form_id: int, body: bytes, flags: int = 0) -> bytes:
    return tag + struct.pack("<IIIHHHH", len(body), flags, form_id, 0, 0, 44, 0) + body


def group(label: bytes, children: bytes) -> bytes:
    return b"GRUP" + struct.pack("<I", 24 + len(children)) + label + struct.pack("<I", 0) + b"\0" * 8 + children


def spell_body(plugin: Path) -> bytes:
    data = plugin.read_bytes()
    cursor = 0
    while cursor + 24 <= len(data):
        tag = data[cursor:cursor + 4]
        size = struct.unpack_from("<I", data, cursor + 4)[0]
        if tag == b"GRUP":
            cursor += 24
            continue
        flags, form_id = struct.unpack_from("<II", data, cursor + 8)
        body = data[cursor + 24:cursor + 24 + size]
        cursor += 24 + size
        if tag == b"SPEL" and (form_id & 0xFFFFFF) == SPELL_LOCAL:
            if flags & 0x00040000:
                raise ValueError("ogdd_VoiceDisarm is compressed; the patch copies an uncompressed record")
            return body
    raise ValueError("ogdd_VoiceDisarm is missing from Diverse Dragons Collection")


def retarget(body: bytes) -> bytes:
    if sha256(body) != BODY_SHA256:
        raise ValueError("ogdd_VoiceDisarm changed; rebase the effect id before shipping this patch")
    found = False
    parts = []
    for tag, payload in subrecords(body):
        if tag == b"EFID":
            effect = struct.unpack("<I", payload)[0]
            if effect != OLD_EFFECT:
                raise ValueError(f"ogdd_VoiceDisarm effect is {effect:#010x}, not {OLD_EFFECT:#010x}")
            payload = struct.pack("<I", NEW_EFFECT)
            found = True
        parts.append(field(tag, payload))
    if not found:
        raise ValueError("ogdd_VoiceDisarm has no effect id")
    patched = b"".join(parts)
    if sha256(patched) == BODY_SHA256:
        raise ValueError("effect id did not change")
    return patched


def plugin_bytes(body: bytes) -> bytes:
    header = field(b"HEDR", struct.pack("<fII", 1.7, 1, 0x800))
    for name in MASTERS:
        header += field(b"MAST", zstr(name)) + field(b"DATA", struct.pack("<Q", 0))
    spell = record(b"SPEL", SPELL_FORM, body)
    return record(b"TES4", 0, header, 0x200) + group(b"SPEL", spell)


def check(data: bytes, body: bytes) -> None:
    if struct.unpack_from("<I", data, 8)[0] & 0x200 == 0:
        raise ValueError("patch is not light")
    masters = [payload.rstrip(b"\0").decode("cp1252") for tag, payload in subrecords(data[24:24 + struct.unpack_from("<I", data, 4)[0]]) if tag == b"MAST"]
    if masters != list(MASTERS):
        raise ValueError(f"master slots changed: {masters}")
    effects = [struct.unpack("<I", payload)[0] for tag, payload in subrecords(body) if tag == b"EFID"]
    if effects != [NEW_EFFECT]:
        raise ValueError(f"written effect ids {effects}")


def build() -> dict:
    original = spell_body(SOURCE)
    patched = retarget(original)
    data = plugin_bytes(patched)
    check(data, patched)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / PLUGIN).write_bytes(data)
    return {
        "plugin": PLUGIN,
        "spell": f"DiverseDragonsCollectionSE.esp:{SPELL_LOCAL:06X}",
        "effect": f"Skyrim.esm:{NEW_EFFECT:06X}",
        "sha256": sha256(data),
    }


def preflight(mo2, dry) -> None:
    report = build()
    if dry:
        print(f"would install {report['plugin']} {report['sha256']}")


def apply(mo2, dry) -> None:
    return None


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
