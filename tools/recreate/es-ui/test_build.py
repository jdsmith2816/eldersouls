"""Pinned MCM input validation and filtered-successor staging fixtures."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import build


class McmInputTests(unittest.TestCase):
    def setup_source(self, root: Path):
        instance = root / "instance"
        source = instance / "mods/Elder Souls - MCM Configuration"
        (source / "scripts/source").mkdir(parents=True)
        (source / "scripts/source/lih_configmenu.psc").write_bytes(b"pinned preset fixture\n")
        (source / "Elder Souls - MCM Config Patch.esp").write_bytes(b"pinned plugin fixture")
        (source / "meta.ini").write_bytes(b"machine-specific metadata is not an input")
        hashes = {path.relative_to(source).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in source.rglob("*") if path.is_file() and path.name != "meta.ini"}
        digest = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return instance, source, digest

    def test_successor_staging_keeps_original_inputs_intact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            instance, source, digest = self.setup_source(root)
            before = {path.relative_to(source): path.read_bytes() for path in source.rglob("*") if path.is_file()}
            with patch.object(build, "MO2", instance), patch.object(build, "MCM_TREE_SHA256", digest):
                self.assertEqual(build.mcm_source(), source)
                output = root / "dist"
                output.mkdir()
                artifacts = build.stage_mcm(output)
                self.assertNotIn("scripts/source/lih_configmenu.psc", artifacts)
                self.assertNotIn("Elder Souls - MCM Config Patch.esp", artifacts)
                self.assertEqual(before, {path.relative_to(source): path.read_bytes() for path in source.rglob("*") if path.is_file()})
                self.assertEqual(build.mcm_source(), source)

    def test_changed_input_is_rejected_without_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            instance, source, digest = self.setup_source(root)
            target = source / "scripts/source/lih_configmenu.psc"
            target.write_bytes(b"wrong bytes")
            with patch.object(build, "MO2", instance), patch.object(build, "MCM_TREE_SHA256", digest):
                with self.assertRaises(ValueError):
                    build.mcm_source()
                self.assertEqual(target.read_bytes(), b"wrong bytes")


class DebugMappingTests(unittest.TestCase):
    def pex(self, strings, debug):
        def string(value):
            raw = value.encode("cp1252")
            return struct.pack(">H", len(raw)) + raw
        return (bytes.fromhex("FA57C0DE") + bytes(12) + string("") * 3 +
                struct.pack(">H", len(strings)) + b"".join(string(value) for value in strings) + debug + bytes(4))

    def test_original_line_map_is_remapped_to_compiled_string_indices(self):
        old_names = ["Script", "", "OnInit"]
        new_names = ["OnInit", "Script", ""]
        original_debug = b"\x01" + bytes(8) + struct.pack(">HHHHBHHH", 1, 0, 1, 2, 0, 2, 10, 11)
        rebuilt_debug = b"\x01" + bytes(8) + struct.pack(">H", 0)
        expected_debug = b"\x01" + bytes(8) + struct.pack(">HHHHBHHH", 1, 1, 2, 0, 0, 2, 10, 11)
        self.assertEqual(build.restore_debug(self.pex(old_names, original_debug), self.pex(new_names, rebuilt_debug)),
                         self.pex(new_names, expected_debug))

    def test_missing_source_debug_symbol_fails_without_dropping_the_map(self):
        debug = b"\x01" + bytes(8) + struct.pack(">HHHHBHH", 1, 0, 1, 2, 0, 1, 10)
        with self.assertRaises(ValueError):
            build.restore_debug(self.pex(["Script", "", "OnInit"], debug), self.pex(["Other"], b"\x00"))


if __name__ == "__main__":
    unittest.main()
