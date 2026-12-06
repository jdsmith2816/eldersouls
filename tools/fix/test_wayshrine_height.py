import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from wayshrine_height import repair
from esp_edit import Plugin


def sub(tag, value):
    return tag + struct.pack("<H", len(value)) + value


def record(tag, form, body, compressed=False):
    if compressed:
        body = struct.pack("<I", len(body)) + zlib.compress(body)
    return tag + struct.pack("<IIIIHH", len(body), 0x40000 if compressed else 0, form, 0, 44, 0) + body


def plugin(path, height, master=False, compressed=False):
    header = sub(b"HEDR", struct.pack("<fII", 1.7, 2, 0x801))
    if master:
        header += sub(b"MAST", b"Wyrmstooth.esp\0") + sub(b"DATA", bytes(8))
    world = sub(b"EDID", b"WyrmstoothWorld\0") + sub(b"MHDT", height) + sub(b"DNAM", b"unchanged")
    body = record(b"WRLD", 0xd62, world, compressed)
    other = record(b"STAT", 0x01000800 if master else 0x800, sub(b"EDID", b"Untouched\0"))
    path.write_bytes(record(b"TES4", 0, header) + b"GRUP" + struct.pack("<I", len(body) + 24)
                     + b"WRLD" + bytes(12) + body + other)


class WayshrineHeightTests(unittest.TestCase):
    def test_only_owned_height_data_changes_and_rebuild_is_stable(self):
        for compressed in (False, True):
            with self.subTest(compressed=compressed), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                terrain, source, output = root / "Wyrmstooth.esp", root / "WayshrinesIFTWyrmstooth.esp", root / "out.esp"
                plugin(terrain, b"owner-height")
                plugin(source, b"stale-height", master=True, compressed=compressed)
                before = Plugin(source)
                receipt = repair(terrain, source, output)
                after = Plugin(output)
                self.assertEqual(receipt["changed_bytes"], 5)
                self.assertEqual(before.header.raw, after.header.raw)
                self.assertEqual(list(after.records())[0].get(b"MHDT"), b"owner-height")
                self.assertEqual(list(before.records())[1].raw, list(after.records())[1].raw)
                original_output = output.read_bytes()
                repair(terrain, source, output)
                self.assertEqual(output.read_bytes(), original_output)

    def test_missing_world_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            terrain, source = root / "Wyrmstooth.esp", root / "WayshrinesIFTWyrmstooth.esp"
            plugin(terrain, b"owner")
            plugin(source, b"stale", master=True)
            source.write_bytes(source.read_bytes().replace(struct.pack("<I", 0xd62), struct.pack("<I", 0xd63), 1))
            with self.assertRaisesRegex(ValueError, "one Wyrmstooth world"):
                repair(terrain, source, root / "out.esp")


if __name__ == "__main__":
    unittest.main()
