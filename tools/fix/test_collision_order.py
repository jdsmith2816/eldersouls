"""The collision reorder puts children first and changes nothing outside the collision trees."""
from __future__ import annotations

import struct
import unittest

from collision_order import COLLISION_OBJECTS, SOURCES, check, child_first, node_collision_at, parse, sha256, source_member

TESTED_VENOM_SAC = "0bafcde0dd86c8db4196304feca8f21059cac08a6a495db05ffb3c6d9d21a0bb"


class CollisionOrder(unittest.TestCase):
    def test_children_first_and_other_blocks_kept(self):
        for source in SOURCES:
            member = source[3]
            with self.subTest(member=member):
                original = source_member(*source[1:])
                with self.assertRaises(ValueError):
                    check(original)
                patched = child_first(original)
                check(patched)
                before, after = parse(original), parse(patched)
                self.assertEqual(sorted(zip(before.types, map(len, before.blocks))), sorted(zip(after.types, map(len, after.blocks))))
                self.assertEqual(after.strings, before.strings)
                for index, kind in enumerate(before.types):
                    if kind.startswith("bhk"):
                        continue
                    old, new = before.blocks[index], after.blocks[index]
                    if old != new:
                        at = node_collision_at(old)
                        self.assertEqual(old[:at] + old[at + 4:], new[:at] + new[at + 4:])
                        self.assertIn(after.types[struct.unpack_from("<i", new, at)[0]], COLLISION_OBJECTS)

    def test_venom_sac_matches_the_mesh_tested_in_game(self):
        self.assertEqual(sha256(child_first(source_member(*SOURCES[0][1:]))), TESTED_VENOM_SAC)


if __name__ == "__main__":
    unittest.main()
