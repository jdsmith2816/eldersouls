"""Rebuild the pinned terrain repair twice and compare the real plugin bytes."""
import importlib.util
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("terrain_fix", ROOT / "tools/fix/landscape.py")
fix = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fix)
from landscape_records import records as terrain_records
PIN = json.loads(fix.PLAN.read_text(encoding="utf-8"))
AVAILABLE = all((ROOT / entry["path"]).is_file() for entry in PIN["inputs"])
EXPECTED = "7d018673babba89a27a37b40c596edc6958499f96b141d6a164bf9e94696a07b"


@unittest.skipUnless(AVAILABLE, "The hash-pinned local terrain inputs are not installed")
class LandscapeFixTests(unittest.TestCase):
    def test_rebuilding_pinned_patch_reproduces_staged_plugin(self):
        folder = ROOT / ".scratch/landscape"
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
            self.assertCountEqual(signatures, [b"TES4", *([b"WRLD"] * 5), *([b"CELL", b"LAND"] * 52)])
            masters, normals = [], {}
            for record, _, owner in terrain_records(first,{b"TES4",b"LAND"}):
                if record.type == "TES4":
                    masters = [value.rstrip(b"\0").decode("cp1252") for tag,value in record.subs if tag == b"MAST"] + [first.name]
                elif owner is not None and masters[record.fid >> 24].casefold() == "dragonborn.esm":
                    normals[owner & 0xFFFFFF] = record.get(b"VNML")
            east = bytes(v for y in range(33) for v in normals[0xEE94][(y*33+32)*3:(y*33+32)*3+3])
            west = bytes(v for y in range(33) for v in normals[0xEE93][y*33*3:y*33*3+3])
            self.assertEqual(east,west,"The replacement must retain the existing full-edge normal repair")
            corner = [normals[key][(y*33+x)*3:(y*33+x)*3+3] for key,x,y in (
                (0xEE94,32,0),(0xEE93,0,0),(0xEEB5,32,32),(0xEEB4,0,32))]
            self.assertEqual(len(set(corner)),1,"Every shared corner normal must agree")

    def test_builder_replaces_a_hardlinked_stage_without_writing_the_other_link(self):
        folder = ROOT / ".scratch/landscape"
        folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            root = Path(temp)
            protected = root / "protected.esp"
            protected.write_bytes(b"previous staged bytes")
            staged = root / "out/mod" / fix.NAME
            staged.parent.mkdir(parents=True)
            os.link(protected,staged)
            self.assertTrue(os.path.samefile(protected,staged))
            output = fix.build(root / "out")
            self.assertEqual(protected.read_bytes(),b"previous staged bytes")
            self.assertFalse(os.path.samefile(protected,output))
            self.assertEqual(fix.seams.digest(output),EXPECTED)

    def test_builder_refuses_instance_output_before_reading_inputs(self):
        with self.assertRaisesRegex(ValueError, "must be staged"):
            fix.build(ROOT / "MO2/mods/never-created")


if __name__ == "__main__":
    unittest.main()
