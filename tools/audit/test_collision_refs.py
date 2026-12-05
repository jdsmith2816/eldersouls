"""A collision reference to a later block is reported. A child-first mesh is not."""
from __future__ import annotations

import struct
import unittest

from tools.audit.asset_paths import forward_finding
from tools.fix.collision_order import check


def skyrim_nif(types, blocks, stream=100):
    names = list(dict.fromkeys(types))
    body = bytearray(b"Gamebryo File Format, Version 20.2.0.7\n")
    body += struct.pack("<IBIII", 0x14020007, 1, 12, len(blocks), stream)
    body += b"\0\0\0"
    body += struct.pack("<H", len(names))
    for name in names:
        raw = name.encode("ascii")
        body += struct.pack("<I", len(raw)) + raw
    for kind in types:
        body += struct.pack("<H", names.index(kind))
    for block in blocks:
        body += struct.pack("<I", len(block))
    body += struct.pack("<III", 0, 0, 0)
    for block in blocks:
        body += block
    body += struct.pack("<II", 1, 0)
    return bytes(body)


class ForwardCollision(unittest.TestCase):
    def test_later_reference_is_reported_and_child_first_is_not(self):
        cases = (
            ("bhkCollisionObject", b"\0" * 6 + struct.pack("<i", 1), "bhkRigidBody", b"\0" * 4),
            ("bhkRigidBody", struct.pack("<i", 1), "bhkCapsuleShape", b"\0" * 4),
            ("bhkListShape", struct.pack("<I", 1) + struct.pack("<i", 1), "bhkConvexVerticesShape", b"\0" * 4),
            ("bhkMoppBvTreeShape", struct.pack("<i", 1), "bhkBoxShape", b"\0" * 4),
        )
        records = [dict(record="toxic.esp:000800", type="MISC", edid="TOX_ChaurusVenomSac", field="MODL", plugin="Toxic.esp")]
        for kind, block, child_kind, child in cases:
            with self.subTest(kind=kind):
                forward = skyrim_nif([kind, child_kind], [block, child])
                finding = forward_finding("meshes/example.nif", forward, records)
                self.assertEqual(finding["referenced"], True)
                self.assertEqual(finding["refs"], [dict(kind=kind, block=0, child=1, child_kind=child_kind)])
                self.assertEqual(finding["records"], records)
                with self.assertRaises(ValueError):
                    check(forward)
                if kind == "bhkCollisionObject":
                    ordered = skyrim_nif(
                        ["bhkCapsuleShape", "bhkRigidBody", "bhkCollisionObject"],
                        [b"\0" * 4, struct.pack("<i", 0), b"\0" * 6 + struct.pack("<i", 1)])
                elif kind == "bhkListShape":
                    ordered = skyrim_nif([child_kind, kind], [child, struct.pack("<I", 1) + struct.pack("<i", 0)])
                else:
                    ordered = skyrim_nif([child_kind, kind], [child, struct.pack("<i", 0)])
                self.assertIsNone(forward_finding("meshes/example.nif", ordered, records))
                check(ordered)

    def test_absent_child_and_unreferenced_mesh(self):
        data = skyrim_nif(["bhkRigidBody"], [struct.pack("<i", -1)])
        self.assertIsNone(forward_finding("meshes/example.nif", data, []))
        check(data)
        forward = skyrim_nif(["bhkRigidBody", "bhkSphereShape"], [struct.pack("<i", 1), b"\0" * 4])
        finding = forward_finding("meshes/example.nif", forward, [])
        self.assertEqual(finding["referenced"], False)
        self.assertEqual(finding["records"], [])


if __name__ == "__main__":
    unittest.main()
