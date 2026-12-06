import struct
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from splash import logo
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "reconstruct"))
from paths import MO2
from nif import parse, patch_textures, textures
from PIL import Image


class TransparentLogoTests(unittest.TestCase):
    def test_only_texture_path_changes_in_each_drawable_logo(self):
        source = (MO2 / "mods/Elder Souls - Main Menu Replacer/meshes/interface/logo/logo.nif").read_bytes()
        original = parse(source)
        self.assertEqual(original.types[2], "NiTriShapeData")
        # Offsets belong to the hash-pinned NiTriShapeData, not arbitrary NIF layouts.
        self.assertEqual(struct.unpack_from("<H", original.blocks[2], 4)[0], 256)
        self.assertEqual(struct.unpack_from("<H", original.blocks[2], 14375)[0], 448)
        self.assertEqual(original.types[5], "NiAlphaProperty")
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            artifacts = logo.build(source, output)
            self.assertEqual(set(artifacts), {
                "textures/esui/menu-transparent.dds",
                *("meshes/interface/logo/" + name for name in logo.LOGOS)})
            for name in logo.LOGOS:
                data = (output / "meshes/interface/logo" / name).read_bytes()
                changed = parse(data)
                self.assertEqual(changed.types, original.types)
                self.assertEqual(changed.tail, original.tail)
                for index, block in enumerate(original.blocks):
                    if index != 4:
                        self.assertEqual(changed.blocks[index], block)
                self.assertEqual(textures(changed.blocks[4]),
                                 [logo.TEXTURE, *textures(original.blocks[4])[1:]])
                restored = patch_textures(data, [{"block": 4, "texture_slot": 0,
                                                 "old": logo.TEXTURE, "new": logo.SOURCE_TEXTURE}])
                self.assertEqual(restored, source)
            with Image.open(output / "textures/esui/menu-transparent.dds") as image:
                self.assertEqual(image.size, (4, 4))
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.tobytes(), bytes(4 * 4 * 4))
            self.assertEqual(artifacts, logo.build(source, output))

    def test_rejects_unpinned_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "pinned hash"):
                logo.build(b"not the pinned logo", Path(temporary))


if __name__ == "__main__":
    unittest.main()
