"""Check the repaired marker against the hash-pinned 1.5.3 mesh, supplied with --source."""
from __future__ import annotations

import argparse
import hashlib
import math
from pathlib import Path
import struct
import tempfile
import unittest

from build_marker import STYLES, EFFECT_SCALE, EFFECT_BRIGHTNESS, build, parse, repair


class MarkerRepair(unittest.TestCase):
    source: Path

    def test_preserves_rendering_and_orders_collision_children_first(self):
        data = self.source.read_bytes()
        fixed_data = repair(data)
        self.assertEqual(hashlib.sha256(fixed_data).hexdigest(),
                         "f0ef6e930553c543ee46c60b75dd770d3aa0ef23ddf6cf3befc91a0246044284")
        original, fixed = parse(data), parse(fixed_data)
        self.assertEqual(fixed.strings, original.strings)
        self.assertEqual(fixed.tail, original.tail)
        self.assertEqual(len(fixed.blocks), len(original.blocks))
        changed = {0, 6, 137, 198, *range(287, 292)}
        for index, block in enumerate(original.blocks):
            if index not in changed:
                self.assertEqual(fixed.blocks[index], block, f"Changed effect or grave block {index}")
                self.assertEqual(fixed.types[index], original.types[index])
        self.assertEqual(fixed.types[287:292], ["bhkCompressedMeshShapeData", "bhkCompressedMeshShape",
                         "bhkMoppBvTreeShape", "bhkRigidBodyT", "bhkCollisionObject"])
        self.assertEqual(fixed.blocks[0][:80], original.blocks[0][:80])
        self.assertEqual(fixed.blocks[0][84:], original.blocks[0][84:])
        self.assertEqual(fixed.blocks[287], original.blocks[291])
        for new, old, offset in [(288, 290, 52), (289, 289, 0), (290, 288, 0), (291, 287, 6)]:
            self.assertEqual(fixed.blocks[new][:offset], original.blocks[old][:offset])
            self.assertEqual(fixed.blocks[new][offset + 4:], original.blocks[old][offset + 4:])
        for parent, offset, child in [(288, 52, 287), (289, 0, 288), (290, 0, 289), (291, 6, 290)]:
            self.assertEqual(struct.unpack_from("<i", fixed.blocks[parent], offset)[0], child)
        self.assertEqual(struct.unpack_from("<i", fixed.blocks[0], 80)[0], 291)
        for index in (6, 137):
            count = struct.unpack_from("<I", fixed.blocks[index], 4)[0]
            self.assertEqual(count, 33)
            for slot in range(count):
                controller = struct.unpack_from("<i", fixed.blocks[index], 16 + slot * 29)[0]
                self.assertNotIn(controller, (94, 98, 102, 103))
        count, cursor = struct.unpack_from("<I", fixed.blocks[198], 4)[0], 8
        for _ in range(count):
            cursor += 4 + struct.unpack_from("<I", fixed.blocks[198], cursor)[0]
            self.assertGreaterEqual(struct.unpack_from("<i", fixed.blocks[198], cursor)[0], 0)
            cursor += 4
        self.assertEqual(cursor, len(fixed.blocks[198]))

    def test_build_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "DeathMarkerFire.nif"
            first = build(self.source, output)
            data = output.read_bytes()
            self.assertEqual(build(self.source, output), first)
            self.assertEqual(output.read_bytes(), data)

    def test_variants_tint_both_loops_and_preserve_stone_and_collision(self):
        repaired = parse(repair(self.source.read_bytes()))
        for variant, colour in STYLES.items():
            with self.subTest(variant=variant):
                fixed = parse(repair(self.source.read_bytes(), variant))
                self.assertEqual(len(fixed.blocks), 293)
                self.assertEqual(fixed.types[292], "NiNode")
                self.assertAlmostEqual(struct.unpack_from("<f", fixed.blocks[292], 64)[0], EFFECT_SCALE)
                self.assertEqual(struct.unpack_from("<6i", fixed.blocks[0], 88), (292, 201, 275, 277, 281, 284))
                self.assertEqual(struct.unpack_from("<8i", fixed.blocks[292], 76),
                                 (199, 200, 202, 203, 205, 206, 207, 258))
                for index in (277, 278, 279, 280, 281, 282, 283, 284, 285, 286, 287, 288, 289, 290, 291):
                    self.assertEqual(fixed.blocks[index], repaired.blocks[index])
                for index in (212, 217, 237, 255, 259):
                    block = fixed.blocks[index]
                    self.assertFalse(struct.unpack_from("<I", block, 12)[0] & 0x10)
                    offset = 60 + struct.unpack_from("<I", block, 36)[0]
                    peak = max(struct.unpack_from("<3f", repaired.blocks[index], offset))
                    expected_colour = [channel * peak * EFFECT_BRIGHTNESS / max(colour) for channel in colour]
                    for actual, expected in zip(struct.unpack_from("<3f", block, offset), expected_colour):
                        self.assertAlmostEqual(actual, expected)
                for index in (12, 46, 77, 129, 143, 157, 170, 194):
                    for offset in (12, 52):
                        peak = max(struct.unpack_from("<3f", repaired.blocks[index], offset))
                        expected_colour = [channel * peak * EFFECT_BRIGHTNESS / max(colour) for channel in colour]
                        for actual, expected in zip(struct.unpack_from("<3f", fixed.blocks[index], offset), expected_colour):
                            self.assertAlmostEqual(actual, expected)
                for index in (216, 236, 258):
                    self.assertEqual(fixed.blocks[index][120], 0)
                self.assertEqual(fixed.tail, repaired.tail)

    def test_surface_flames_fit_above_the_stone_without_inherited_vertex_hue(self):
        original = parse(self.source.read_bytes())
        for variant in STYLES:
            fixed = parse(repair(self.source.read_bytes(), variant))
            for index, parent, maximum in ((211, 210, 90.0), (254, 207, 130.0)):
                before, after = original.blocks[index], fixed.blocks[index]
                descriptor = struct.unpack_from("<Q", after, 100)[0]
                stride = (descriptor & 15) * 4
                colour = ((descriptor >> 24) & 15) * 4
                centre, radius = struct.unpack_from("<3f", after, 72), struct.unpack_from("<f", after, 84)[0]
                points = []
                for vertex in range(struct.unpack_from("<H", after, 110)[0]):
                    offset = 116 + vertex * stride
                    point = struct.unpack_from("<3f", after, offset)
                    points.append(point)
                    self.assertEqual(after[offset:offset + 4], before[offset:offset + 4])
                    self.assertEqual(after[offset + 8:offset + colour], before[offset + 8:offset + colour])
                    self.assertEqual(after[offset + colour + 3], before[offset + colour + 3])
                    peak = max(before[offset + colour:offset + colour + 3])
                    self.assertEqual(after[offset + colour:offset + colour + 3], bytes((peak, peak, peak)))
                    self.assertLessEqual(math.dist(centre, point), radius + 0.0001)
                top = max(point[1] for point in points) * struct.unpack_from("<f", after, 64)[0]
                top += struct.unpack_from("<f", fixed.blocks[parent], 20)[0]
                top = top * struct.unpack_from("<f", fixed.blocks[292], 64)[0] + struct.unpack_from("<f", fixed.blocks[292], 24)[0]
                self.assertGreater(top, 63.129)
                self.assertLess(top, maximum)

    def test_fire_emitter_starts_at_the_stone_top_with_a_short_lived_flame(self):
        for variant in STYLES:
            fixed = parse(repair(self.source.read_bytes(), variant))
            emitter = fixed.blocks[221]
            self.assertAlmostEqual(struct.unpack_from("<f", emitter, 13)[0], 45.6, places=4)
            self.assertAlmostEqual(struct.unpack_from("<f", emitter, 61)[0], 1.75)
            self.assertLess(sum(struct.unpack_from("<2f", emitter, 61)), 2.3)
            anchor = struct.unpack_from("<f", fixed.blocks[208], 20)[0]
            height = anchor * struct.unpack_from("<f", fixed.blocks[292], 64)[0]
            height += struct.unpack_from("<f", fixed.blocks[292], 24)[0]
            self.assertGreater(height, 63.129)
            self.assertLess(height, 65.0)
            self.assertAlmostEqual(struct.unpack_from("<f", fixed.blocks[227], 33)[0], -90.0, places=4)
            self.assertAlmostEqual(struct.unpack_from("<f", fixed.blocks[231], 33)[0], 54.0)

    def test_variant_builds_are_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            for variant in STYLES:
                output = Path(directory) / (variant + ".nif")
                first = build(self.source, output, variant)
                data = output.read_bytes()
                self.assertEqual(build(self.source, output, variant), first)
                self.assertEqual(output.read_bytes(), data)
                fixed = parse(data)
                self.assertEqual(first["light"]["rgb"], [round(channel * 255) for channel in STYLES[variant]])
                self.assertEqual(first["light"]["offset"], list(struct.unpack_from("<3f", fixed.blocks[201], 16)))
                self.assertEqual(fixed.blocks[201], parse(self.source.read_bytes()).blocks[201])

    def test_rejects_source_as_output(self):
        with self.assertRaisesRegex(ValueError, "separate file"):
            build(self.source, self.source)

    def test_rejects_another_source(self):
        with self.assertRaisesRegex(ValueError, "retained 1.5.3"):
            repair(b"another mesh")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    args, remaining = parser.parse_known_args()
    MarkerRepair.source = args.source
    unittest.main(argv=[__file__, *remaining])
