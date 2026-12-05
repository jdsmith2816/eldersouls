"""The CFTO rebuild changes the class identity, not the ferry contract or opcodes."""
import hashlib
from pathlib import Path
import struct
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zipfile

from tools.audit.export_integrity import compare_functions, papyrus
from tools.fix import cfto_fragment as cfto


def fixture():
    strings = ["KmodFerryWindhelmScript01", "", "TopicInfo", "None", "Fragment_1", "Fragment_0",
               "DestinationMarker", "ObjectReference", "KmodFerryCost", "GlobalVariable"]
    def u16(value):
        return struct.pack(">H", value)
    def text(value):
        value = value.encode("cp1252")
        return u16(len(value)) + value
    def function(name, value):
        return (u16(name) + u16(3) + u16(1) + bytes(5) + u16(0) + u16(0) + u16(1)
                + bytes([26, 3]) + struct.pack(">i", value))
    properties = b"".join(u16(name) + u16(typ) + u16(1) + bytes(4) + bytes([4]) + u16(name)
                          for name, typ in ((6, 7), (8, 9)))
    body = (u16(2) + u16(1) + bytes(4) + u16(1) + u16(0) + u16(2) + properties
            + u16(1) + u16(1) + u16(2) + function(4, 7) + function(5, 9))
    debug = bytes([1]) + bytes(8) + u16(2)
    debug += b"".join(u16(0) + u16(1) + u16(fn) + bytes(1) + u16(1) + u16(42) for fn in (4, 5))
    return (struct.pack(">IBBHQ", 0xFA57C0DE, 3, 2, 1, 123) + text("donor.psc") + text("author")
            + text("machine") + u16(len(strings)) + b"".join(map(text, strings)) + debug + u16(0)
            + u16(1) + u16(0) + struct.pack(">I", len(body) + 4) + body)


class CftoFragmentTests(unittest.TestCase):
    def test_rebuild_preserves_properties_debug_and_fragment_opcodes(self):
        donor = fixture()
        with patch.object(cfto, "DONOR_SHA256", hashlib.sha256(donor).hexdigest()):
            rebuilt, rows = cfto.rebuild(donor)
        before, after = papyrus.pex(donor), papyrus.pex(rebuilt)
        self.assertEqual(after["objects"][0]["name"], "TIF__051F5F71")
        self.assertEqual(after["objects"][0]["parent"], "TopicInfo")
        self.assertEqual(after["header"], before["header"])
        self.assertEqual(after["objects"][0]["properties"], before["objects"][0]["properties"])
        self.assertEqual(after["debug"], [{**row, "object": "TIF__051F5F71"} for row in before["debug"]])
        self.assertEqual({row["function"] for row in rows}, {"::fragment_1", "::fragment_0"})
        self.assertTrue(all(row["original_sha256"] == row["rebuilt_sha256"] for row in rows))
        functions = {fn["name"]: fn for fn in after["objects"][0]["states"][0]["functions"]}
        self.assertEqual(functions["Fragment_1"]["instructions"][0]["args"][0]["value"], 7)
        self.assertEqual(functions["Fragment_0"]["instructions"][0]["args"][0]["value"], 9)
        changed = rebuilt[:-1] + bytes([10])
        self.assertTrue(any(row["status"] == "unintended_change" for row in compare_functions(donor, changed, "", "")))

    def test_changed_donor_is_rejected(self):
        with self.assertRaises(ValueError):
            cfto.rebuild(fixture())

    def test_build_ships_only_pex_and_repeats_identically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "fixture.zip"
            donor = fixture()
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr(cfto.MEMBER, donor)
                output.writestr("Scripts/Source/donor.psc", "never ship exported source")
                output.writestr("CFTO.esp", "never replace the plugin")
            out = root / "out"
            with patch.object(cfto, "ARCHIVE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()), \
                    patch.object(cfto, "DONOR_SHA256", hashlib.sha256(donor).hexdigest()):
                first = cfto.build(archive, out)
                original = (out / "mod/Scripts/TIF__051F5F71.pex").read_bytes()
                self.assertEqual(cfto.build(archive, out), first)
                self.assertEqual((out / "mod/Scripts/TIF__051F5F71.pex").read_bytes(), original)
            self.assertEqual([p.relative_to(out / "mod").as_posix() for p in (out / "mod").rglob("*") if p.is_file()],
                             ["Scripts/TIF__051F5F71.pex"])

    def test_archive_mismatch_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "wrong.zip"
            archive.write_bytes(b"not the pinned archive")
            with self.assertRaises(ValueError):
                cfto.build(archive, root / "out")
            self.assertFalse((root / "out").exists())

    def test_manifest_selects_only_generated_pex(self):
        manifest = tomllib.loads((cfto.ROOT / "tools/upgrade/manifest.toml").read_text(encoding="utf-8"))
        entry = next(row for row in manifest["mod"] if row["name"] == "Elder Souls - CFTO Missing Fragment")
        self.assertEqual(entry["source"], ".scratch/cfto-fragment/mod")
        self.assertEqual(entry["files"], {"Scripts/TIF__051F5F71.pex": "Scripts"})
        self.assertEqual(entry["above"], "Carriage and Ferry Travel Overhaul - Fixes and Winterhold")
        self.assertNotIn("replaces", entry)


if __name__ == "__main__":
    unittest.main()
