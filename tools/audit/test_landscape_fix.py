"""Rebuild the pinned terrain repair twice and compare the real plugin bytes."""
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("terrain_fix", ROOT / "tools/fix/landscape.py")
fix = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fix)
PIN = json.loads(fix.PLAN.read_text(encoding="utf-8"))
AVAILABLE = all((ROOT / entry["path"]).is_file() for entry in PIN["inputs"])
EXPECTED = "5ffb8cacc96e2e499450d9b086a8b5d268a1743e95b33f898487629b8b9f7edb"


@unittest.skipUnless(AVAILABLE, "The hash-pinned local terrain inputs are not installed")
class LandscapeFixTests(unittest.TestCase):
    def test_rebuilding_pinned_patch_reproduces_staged_plugin(self):
        folder = ROOT / ".scratch/landscape-fix"
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            first = fix.build(Path(temp) / "first")
            second = fix.build(Path(temp) / "second")
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(fix.seams.digest(first), EXPECTED)
            self.assertTrue(struct.unpack_from("<I", first.read_bytes(), 8)[0] & 0x200)
            signatures = []
            data = first.read_bytes()

            def records(start, end):
                while start < end:
                    signature = data[start:start + 4]
                    length = struct.unpack_from("<I", data, start + 4)[0]
                    if signature == b"GRUP":
                        records(start + 24, start + length)
                        start += length
                    else:
                        signatures.append(signature)
                        start += 24 + length
                self.assertEqual(start, end)

            records(0, len(data))
            self.assertCountEqual(signatures, [b"TES4", b"WRLD", *([b"CELL", b"LAND"] * 3)])

    def test_builder_refuses_instance_output_before_reading_inputs(self):
        with self.assertRaisesRegex(ValueError, "must be staged"):
            fix.build(ROOT / "MO2/mods/never-created")


if __name__ == "__main__":
    unittest.main()
