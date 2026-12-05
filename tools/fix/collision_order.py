"""Put every collision child block before the block that references it.

All 14,407 rigid bodies in the vanilla Meshes0 and Meshes1 archives follow their
shape, and every vanilla collision reference points to an earlier block. These
meshes store a rigid body or collision object before a block it references. A
dropped Chaurus Venom Sac null-reads its rigid body shape at
SkyrimSE.exe+0B4A908; the same file in vanilla order settles.

For each hash-pinned source member, the builder reorders the blocks of each
collision tree into child-first order inside the slots the tree already uses,
then rewrites the tree's references and the owning node's collision reference.
No other block moves or changes. Outputs go to .scratch/collision-order/<mod>.
python tools/upgrade/apply.py installs each mod after this build.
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

OUT = ROOT / ".scratch/collision-order"
DOWNLOADS = MO2 / "downloads"

# (mod folder, archive, archive SHA-256, member, member SHA-256[, BSA inside the archive])
SOURCES = [
    ("venom-sac", "Toxic-42416-1-0-1605477611.7z",
     "ed048d1c8a906dec5bcc7bcf34a1b197855f4d830c24bd82a6d4226e91456515",
     "meshes/MLQ/venomsac.nif", "fb60e490fa872b2ded646d85e919ea36f9be4d9b6637b1e9107107443e6602e2"),
    ("relics-of-hyrule", "Relics of Hyrule Special Edition 6.6.1 - March 2021-12244-6-6-1-1616551924.7z",
     "caa22eca36dd051e63c4ab62ba67d6377482d0f619accfec60dbb517fe91d218",
     "meshes/armor/majorasmask/Stone Mask/StoneMaskgnd.nif", "4e34466f53332a219ecb7277e06d43039528e22d581e49d3c58013ee36ab2ca2"),
    ("relics-of-hyrule", "Relics of Hyrule Special Edition 6.6.1 - March 2021-12244-6-6-1-1616551924.7z",
     "caa22eca36dd051e63c4ab62ba67d6377482d0f619accfec60dbb517fe91d218",
     "meshes/weapons/hylian/Gerudo/SerpentSword/Ophidian_SwordOStatue.nif", "23f77238859873593bf90a2bc91dd71b63f63098afab087fe606cedc8f6130b8"),
    ("wintersun", "Wintersun 3.1.6-22506-3-1-6-1580062174.zip",
     "c05196136527c0a25501dce60ef726dcc5bdabc8d4793550f456b63a3c6a2deb",
     "meshes/wintersun/elkskeleton/skeleton3.nif", "942f34f6ef964cf48c76a8654bc465fc18aa3c9666c5023f542b8bccb182a0c2",
     "Wintersun - Faiths of Skyrim.bsa"),
]

COLLISION_OBJECTS = {"bhkCollisionObject", "bhkNPCollisionObject", "bhkSPCollisionObject", "bhkBlendCollisionObject"}
SINGLE_CHILD = {"bhkRigidBody", "bhkRigidBodyT", "bhkConvexTransformShape", "bhkTransformShape", "bhkMoppBvTreeShape"}
PHANTOMS = {"bhkSimpleShapePhantom"}
LEAVES = {"bhkConvexVerticesShape", "bhkBoxShape", "bhkCapsuleShape", "bhkSphereShape"}
COLLISION_BODY_AT = 6


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def child_refs(kind: str, block: bytes) -> list[tuple[int, int]]:
    """(byte offset, block index) of each collision reference a collision block holds."""
    if kind in COLLISION_OBJECTS:
        return [(COLLISION_BODY_AT, struct.unpack_from("<i", block, COLLISION_BODY_AT)[0])]
    if kind in SINGLE_CHILD or kind in PHANTOMS:
        return [(0, struct.unpack_from("<i", block, 0)[0])]
    if kind == "bhkListShape":
        count = struct.unpack_from("<I", block, 0)[0]
        return [(4 + 4 * slot, struct.unpack_from("<i", block, 4 + 4 * slot)[0]) for slot in range(count)]
    if kind in LEAVES:
        return []
    raise ValueError(f"No reference layout for {kind}")


def node_collision_at(block: bytes) -> int:
    """Offset of NiAVObject's collision reference (Skyrim LE and SE): name, extra data, controller, flags, transform."""
    extra = struct.unpack_from("<I", block, 4)[0]
    return 4 + 4 + 4 * extra + 4 + 4 + 12 + 36 + 4


def type_table_offset(data: bytes) -> int:
    cursor = data.index(b"\n") + 1 + 4 + 1 + 4 + 4 + 4
    for _ in range(3):
        cursor += 1 + data[cursor]
    return cursor


def serialize(data: bytes, types: list[str], blocks: list[bytes]) -> bytes:
    """Rewrite the header's type table, block type indexes and sizes for a new block order."""
    nif = parse(data)
    names = list(dict.fromkeys(types))
    header = bytearray(data[:type_table_offset(data)])
    header += struct.pack("<H", len(names))
    for name in names:
        header += struct.pack("<I", len(name)) + name.encode("ascii")
    header += b"".join(struct.pack("<H", names.index(kind)) for kind in types)
    header += b"".join(struct.pack("<I", len(block)) for block in blocks)
    header += nif.header[nif.size_offset + 4 * len(nif.blocks):]
    return bytes(header) + b"".join(blocks) + nif.tail


def child_first(data: bytes) -> bytes:
    nif = parse(data)
    types, blocks = list(nif.types), [bytearray(block) for block in nif.blocks]
    moves = {}
    for root, kind in enumerate(nif.types):
        if kind not in COLLISION_OBJECTS:
            continue
        order = []

        def visit(index: int) -> None:
            for _, child in child_refs(nif.types[index], nif.blocks[index]):
                if child >= 0 and child not in order:
                    visit(child)
            order.append(index)

        visit(root)
        for old, new in zip(order, sorted(order)):
            moves[old] = new
        target = struct.unpack_from("<i", nif.blocks[root], 0)[0]
        at = node_collision_at(nif.blocks[target])
        if struct.unpack_from("<i", nif.blocks[target], at)[0] != root:
            raise ValueError(f"Node {target} does not reference collision object {root}")
        struct.pack_into("<i", blocks[target], at, moves[root])
    if all(old == new for old, new in moves.items()):
        raise ValueError("Collision blocks are already child-first")
    for old in moves:
        for offset, child in child_refs(nif.types[old], nif.blocks[old]):
            if child >= 0:
                struct.pack_into("<i", blocks[old], offset, moves[child])
    edited = list(blocks)
    for old, new in moves.items():
        types[new], blocks[new] = nif.types[old], edited[old]
    reordered = serialize(data, types, [bytes(block) for block in blocks])
    check(reordered)
    written = parse(reordered)
    untouched = [index for index in range(len(nif.blocks)) if index not in moves.values()]
    if written.strings != nif.strings or written.tail != nif.tail or sorted(map(len, written.blocks)) != sorted(map(len, nif.blocks)):
        raise ValueError("Reorder changed the NIF envelope")
    for index in untouched:
        if written.types[index] != nif.types[index]:
            raise ValueError(f"Reorder moved block {index}")
    return reordered


def later_refs(data: bytes) -> list[dict]:
    """Collision references that point at this block or a later one."""
    nif = parse(data)
    found = []
    for index, kind in enumerate(nif.types):
        if kind in COLLISION_OBJECTS or kind in SINGLE_CHILD or kind in PHANTOMS or kind == "bhkListShape":
            for _, child in child_refs(kind, nif.blocks[index]):
                if child >= index:
                    child_kind = nif.types[child] if 0 <= child < len(nif.types) else None
                    found.append(dict(kind=kind, block=index, child=child, child_kind=child_kind))
    return found


def check(data: bytes) -> None:
    """Every collision reference points to an earlier block, as in vanilla."""
    later = later_refs(data)
    if later:
        row = later[0]
        raise ValueError(f"{row['kind']} {row['block']} references later block {row['child']}")

def source_member(archive: str, archive_sha256: str, member: str, member_sha256: str, bsa: str | None = None) -> bytes:
    path = DOWNLOADS / archive
    digest = sha256(path.read_bytes())
    if digest != archive_sha256:
        raise ValueError(f"{archive} hash changed: {digest}")
    with tempfile.TemporaryDirectory() as tmp:
        if bsa is None:
            subprocess.run(["7z", "e", "-y", f"-o{tmp}", str(path), member.replace("/", "\\")], check=True, capture_output=True)
            data = (Path(tmp) / Path(member).name).read_bytes()
        else:
            subprocess.run(["7z", "e", "-y", f"-o{tmp}", str(path), bsa], check=True, capture_output=True)
            from wjlib import BsaReader
            reader = BsaReader(Path(tmp) / bsa)
            try:
                data = reader.read(member.replace("/", "\\"))
            finally:
                reader.close()
    if sha256(data) != member_sha256:
        raise ValueError(f"{member} does not match the pinned member")
    return data


def build() -> list[dict]:
    report = []
    for row in SOURCES:
        folder, member, member_sha256 = row[0], row[3], row[4]
        patched = child_first(source_member(*row[1:]))
        output = OUT / folder / member
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(patched)
        report.append({"mod": folder, "member": member, "member_sha256": member_sha256,
                       "output": output.relative_to(ROOT).as_posix(), "output_sha256": sha256(patched)})
    (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def preflight(mo2, dry) -> None:
    report = build()
    if dry:
        for row in report:
            print(f"would install {row['member']} {row['output_sha256']}")


def apply(mo2, dry) -> None:
    return None


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
