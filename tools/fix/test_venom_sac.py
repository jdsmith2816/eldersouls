"""The venom sac patch puts the capsule before its rigid body and leaves every other block."""
from __future__ import annotations

import unittest

from venom_sac import BODY, COLLISION, SHAPE, parse, patch, ref, source_mesh


class VenomSacBlockOrder(unittest.TestCase):
    def test_shape_precedes_body_and_references_follow(self):
        original = parse(source_mesh())
        patched = parse(patch(source_mesh()))
        self.assertEqual(patched.types[BODY:COLLISION + 1], ["bhkCapsuleShape", "bhkRigidBody", "bhkCollisionObject"])
        self.assertEqual(patched.blocks[BODY], original.blocks[SHAPE])
        self.assertEqual(ref(patched.blocks[SHAPE], 0), BODY)
        self.assertEqual(patched.blocks[SHAPE][4:], original.blocks[BODY][4:])
        self.assertEqual(ref(patched.blocks[COLLISION], 6), SHAPE)
        self.assertEqual(patched.blocks[COLLISION][:6] + patched.blocks[COLLISION][10:], original.blocks[COLLISION][:6] + original.blocks[COLLISION][10:])
        untouched = [index for index in range(len(original.blocks)) if index not in (BODY, SHAPE, COLLISION)]
        self.assertEqual([patched.blocks[index] for index in untouched], [original.blocks[index] for index in untouched])
        self.assertEqual(patched.strings, original.strings)


if __name__ == "__main__":
    unittest.main()
