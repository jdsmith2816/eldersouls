"""Repair the Chaurus Venom Sac collision without replacing Toxic's plugin.

Toxic 1.0's venomsac.nif stores its bhkRigidBody (block 3) before the
bhkCapsuleShape it uses (block 4). Every vanilla rigid body follows its shape.
When the sac drops, the cell simulation null-reads that rigid body's shape at
SkyrimSE.exe+0B4A908. The same mesh with only these two blocks swapped settles.
1.5.3 shipped the same mesh bytes.

The builder reads the hash-pinned download member and writes one loose mesh
under .scratch/venom-sac/mod. It swaps the two blocks and their two references
and changes nothing else. python tools/upgrade/apply.py installs the mod after
this build.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT / "tools/fix/monsters"))
from nif import parse
from paths import MO2

OUT = ROOT / ".scratch/venom-sac"
MOD = OUT / "mod"
MESH = MOD / "meshes/MLQ/venomsac.nif"

ARCHIVE = MO2 / "downloads/Toxic-42416-1-0-1605477611.7z"
ARCHIVE_SHA256 = "ed048d1c8a906dec5bcc7bcf34a1b197855f4d830c24bd82a6d4226e91456515"
MEMBER = "meshes/MLQ/venomsac.nif"
MEMBER_SHA256 = "fb60e490fa872b2ded646d85e919ea36f9be4d9b6637b1e9107107443e6602e2"
MEMBER_SIZE = 13284
BODY, SHAPE, COLLISION = 3, 4, 5
BODY_SHAPE_REF = 0
COLLISION_BODY_REF = 6


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_mesh() -> bytes:
    digest = sha256(ARCHIVE.read_bytes())
    if digest != ARCHIVE_SHA256:
        raise ValueError(f"Toxic archive hash changed: {digest}")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["7z", "e", "-y", f"-o{tmp}", str(ARCHIVE), MEMBER.replace("/", "\\")],
            check=True, capture_output=True)
        data = (Path(tmp) / "venomsac.nif").read_bytes()
    if len(data) != MEMBER_SIZE or sha256(data) != MEMBER_SHA256:
        raise ValueError("Toxic venomsac.nif member does not match the pinned mesh")
    return data


def ref(block: bytes, offset: int) -> int:
    return struct.unpack_from("<i", block, offset)[0]


def with_ref(block: bytes, offset: int, value: int) -> bytes:
    patched = bytearray(block)
    struct.pack_into("<i", patched, offset, value)
    return bytes(patched)


def type_table_offset(data: bytes) -> int:
    """Byte offset of the header's block type count, after the three export strings."""
    cursor = data.index(b"\n") + 1 + 4 + 1 + 4 + 4 + 4
    for _ in range(3):
        cursor += 1 + data[cursor]
    return cursor


def serialize(data: bytes, types: list[str], blocks: list[bytes]) -> bytes:
    """Rewrite the header's type table, block type indexes and sizes for a new block order."""
    nif = parse(data)
    names = list(dict.fromkeys(types))
    start = type_table_offset(data)
    header = bytearray(data[:start])
    header += struct.pack("<H", len(names))
    for name in names:
        header += struct.pack("<I", len(name)) + name.encode("ascii")
    header += b"".join(struct.pack("<H", names.index(kind)) for kind in types)
    header += b"".join(struct.pack("<I", len(block)) for block in blocks)
    header += nif.header[nif.size_offset + 4 * len(nif.blocks):]
    return bytes(header) + b"".join(blocks) + nif.tail


def patch(data: bytes) -> bytes:
    nif = parse(data)
    if nif.types[BODY:COLLISION + 1] != ["bhkRigidBody", "bhkCapsuleShape", "bhkCollisionObject"]:
        raise ValueError(f"Unexpected collision blocks: {nif.types[BODY:COLLISION + 1]}")
    body, shape, collision = nif.blocks[BODY], nif.blocks[SHAPE], nif.blocks[COLLISION]
    if ref(body, BODY_SHAPE_REF) != SHAPE or ref(collision, COLLISION_BODY_REF) != BODY:
        raise ValueError("Collision references are not the pinned shape-after-body order")
    types, blocks = list(nif.types), list(nif.blocks)
    types[BODY], types[SHAPE] = "bhkCapsuleShape", "bhkRigidBody"
    blocks[BODY] = shape
    blocks[SHAPE] = with_ref(body, BODY_SHAPE_REF, BODY)
    blocks[COLLISION] = with_ref(collision, COLLISION_BODY_REF, SHAPE)
    patched = serialize(data, types, blocks)
    written = parse(patched)
    if written.types != types or written.blocks != blocks or written.strings != nif.strings or written.tail != nif.tail:
        raise ValueError("Block swap changed the NIF envelope")
    return patched


def build() -> dict:
    original = source_mesh()
    patched = patch(original)
    MESH.parent.mkdir(parents=True, exist_ok=True)
    MESH.write_bytes(patched)
    report = {
        "archive_sha256": ARCHIVE_SHA256,
        "member": MEMBER,
        "member_sha256": MEMBER_SHA256,
        "output": MESH.relative_to(ROOT).as_posix(),
        "output_sha256": sha256(patched),
        "types": parse(patched).types[:COLLISION + 1],
    }
    (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def preflight(mo2, dry) -> None:
    report = build()
    if dry:
        print(f"would install venomsac.nif {report['output_sha256']}")


def apply(mo2, dry) -> None:
    return None


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
