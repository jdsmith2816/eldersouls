"""Repair and tint the hash-pinned 1.5.3 fire grave for visual review."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.fix.collision_order import serialize
from tools.fix.monsters.nif import parse

SOURCE_SHA256 = "59909c0b0e35fe9f5ce1b4b585fc3e9346f5ce33243a3c7aafb6643a1bc0f3c4"
MODEL = "meshes/ElderSoulsDeath/DeathMarkerFire.nif"
STYLES = {
    "soul": (0.60, 0.90, 0.68),
    "ember": (0.72, 0.19, 0.025),
    "crimson": (0.52, 0.009, 0.023),
}
EFFECT_SCALE = 0.14
EFFECT_HEIGHT = 55.0
EFFECT_BRIGHTNESS = 0.55
SURFACE_HEIGHT_SCALES = ((211, 0.04), (254, 0.15))
DEFAULT_VARIANT = "soul"
SOURCE = ROOT / "lanes/original/mods/Elder Souls - Death/meshes/ElderSoulsDeath/DeathMarker.new.nif"


def repair(data: bytes, variant: str | None = None) -> bytes:
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise ValueError("Expected the retained 1.5.3 DeathMarker.new.nif")
    nif = parse(data)
    blocks, types = list(nif.blocks), list(nif.types)
    for index in (6, 137):
        block = blocks[index]
        count = struct.unpack_from("<I", block, 4)[0]
        entries = [block[12 + slot * 29:12 + (slot + 1) * 29] for slot in range(count)]
        kept = [entry for entry in entries if struct.unpack_from("<i", entry, 4)[0] not in (94, 98, 102, 103)]
        blocks[index] = (block[:4] + struct.pack("<I", len(kept)) + block[8:12] + b"".join(kept)
                         + block[12 + count * 29:])
    block, cursor, kept = blocks[198], 8, []
    for _ in range(struct.unpack_from("<I", block, 4)[0]):
        start = cursor
        cursor += 4 + struct.unpack_from("<I", block, cursor)[0]
        target = struct.unpack_from("<i", block, cursor)[0]
        cursor += 4
        if target != -1:
            kept.append(block[start:cursor])
    blocks[198] = block[:4] + struct.pack("<I", len(kept)) + b"".join(kept)

    # Havok creates each native shape during linking, before later NIF blocks link.
    order = (291, 290, 289, 288, 287)
    moved = {old: new for new, old in enumerate(order, 287)}
    root = bytearray(blocks[0])
    struct.pack_into("<i", root, 80, moved[287])
    blocks[0] = bytes(root)
    for old in order:
        block = bytearray(nif.blocks[old])
        offset = {287: 6, 288: 0, 289: 0, 290: 52}.get(old)
        if offset is not None:
            child = struct.unpack_from("<i", block, offset)[0]
            struct.pack_into("<i", block, offset, moved[child])
        blocks[moved[old]], types[moved[old]] = bytes(block), nif.types[old]
    if variant is not None:
        colour = STYLES[variant]
        # The billboard maps these meshes' local Y axis to the flame's height.
        for index, height_scale in SURFACE_HEIGHT_SCALES:
            block = bytearray(blocks[index])
            descriptor = struct.unpack_from("<Q", block, 100)[0]
            stride = (descriptor & 15) * 4
            colour_offset = ((descriptor >> 24) & 15) * 4
            points = []
            for vertex in range(struct.unpack_from("<H", block, 110)[0]):
                offset = 116 + vertex * stride
                y = struct.unpack_from("<f", block, offset + 4)[0]
                struct.pack_into("<f", block, offset + 4, y * height_scale)
                peak = max(block[offset + colour_offset:offset + colour_offset + 3])
                block[offset + colour_offset:offset + colour_offset + 3] = bytes((peak, peak, peak))
                points.append(struct.unpack_from("<3f", block, offset))
            centre = tuple((min(p[axis] for p in points) + max(p[axis] for p in points)) / 2
                           for axis in range(3))
            struct.pack_into("<4f", block, 72, *centre, max(math.dist(centre, p) for p in points))
            blocks[index] = bytes(block)
        def recolour(block, offset):
            peak = max(struct.unpack_from("<3f", block, offset))
            struct.pack_into("<3f", block, offset,
                             *(channel * peak * EFFECT_BRIGHTNESS / max(colour) for channel in colour))
        for index in (212, 217, 237, 255, 259):
            block = bytearray(blocks[index])
            flags = struct.unpack_from("<I", block, 12)[0]
            # Keep each palette's opacity, but use the authored RGB rather than its blue RGB.
            struct.pack_into("<I", block, 12, flags & ~0x10)
            texture_length = struct.unpack_from("<I", block, 36)[0]
            recolour(block, 60 + texture_length)
            blocks[index] = bytes(block)
        # Both sequences animate the effect colours, so a base-colour edit alone is transient.
        for index in (12, 46, 77, 129, 143, 157, 170, 194):
            block = bytearray(blocks[index])
            for offset in (12, 52):
                recolour(block, offset)
            blocks[index] = bytes(block)
        for index in (11, 45, 76, 128, 142, 156, 169, 193):
            block = bytearray(blocks[index])
            recolour(block, 0)
            blocks[index] = bytes(block)
        for index in (216, 236):
            block = bytearray(blocks[index])
            block[120] = 0
            blocks[index] = bytes(block)
        # Fit the fire particles themselves; their original lifetime still makes a pillar at this parent scale.
        emitter = bytearray(blocks[221])
        for offset, factor in ((13, 0.2), (17, 0.2), (61, 0.35), (65, 0.35)):
            struct.pack_into("<f", emitter, offset, struct.unpack_from("<f", emitter, offset)[0] * factor)
        blocks[221] = bytes(emitter)
        for index in (208, 210):
            anchor = bytearray(blocks[index])
            struct.pack_into("<f", anchor, 20, 64.0)
            blocks[index] = bytes(anchor)
        for index in (227, 231):
            force = bytearray(blocks[index])
            struct.pack_into("<f", force, 33, struct.unpack_from("<f", force, 33)[0] * 0.2)
            blocks[index] = bytes(force)
        # Keep the light anchor and stone outside the effect's scale.
        root = bytearray(blocks[0])
        effect_children = tuple(child for child in struct.unpack_from("<9i", root, 88) if child != 201)
        stone_children = root[124:140]
        blocks[0] = bytes(root[:84]) + struct.pack("<I2i", 6, 292, 201) + stone_children + bytes(root[140:])
        parent = bytearray(nif.blocks[199][:72])
        struct.pack_into("<i", parent, 0, -1)
        struct.pack_into("<3f", parent, 16, 0.0, 0.0, EFFECT_HEIGHT)
        struct.pack_into("<f", parent, 64, EFFECT_SCALE)
        blocks.append(bytes(parent) + struct.pack("<I8iI", 8, *effect_children, 0))
        types.append("NiNode")
    result = bytearray(serialize(data, types, blocks))
    struct.pack_into("<I", result, data.index(b"\n") + 10, len(blocks))
    return bytes(result)


def build(source: Path, output: Path, variant: str | None = DEFAULT_VARIANT) -> dict:
    if source.resolve() == output.resolve():
        raise ValueError("Generate to a separate file")
    data = repair(source.read_bytes(), variant)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    report = {"source": str(source.resolve()), "source_sha256": SOURCE_SHA256,
              "output_sha256": hashlib.sha256(data).hexdigest(),
              "model": MODEL, "variant": variant, "bytes": len(data)}
    if variant is not None:
        nif = parse(data)
        local = struct.unpack_from("<3f", nif.blocks[201], 16)
        report["light"] = {"rgb": [round(channel * 255) for channel in STYLES[variant]],
                           "radius": 200, "fade": 0.65,
                           "offset": list(local)}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/death-fix/marker" / MODEL)
    parser.add_argument("--variant", choices=STYLES, default=DEFAULT_VARIANT)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.out, args.variant), indent=2))
