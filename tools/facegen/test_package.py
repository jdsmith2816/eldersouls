"""Scratch-only checks for FaceGen partitioning and archive acceptance."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("facegen_package", Path(__file__).with_name("package.py"))
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)
from wjlib import write_bsa


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stage = self.root / "stage"
        self.stage.mkdir()

    def row(self, path, loose=False, size=4):
        source = self.root / "source" / path
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(b"face")
        return {"path": path, "source": source.relative_to(self.root).as_posix(),
                "sha256": hashlib.sha256(b"face").hexdigest(), "bytes": size,
                "loose": loose, "key": path}

    def test_prepare_splits_by_uncompressed_budget_and_retains_loose(self):
        first = self.row("meshes/one.nif", size=package.MAX_BYTES - 10_000_000)
        second = self.row("meshes/two.nif")
        tint = self.row("textures/one.dds")
        loose = self.row("meshes/beast.nif", loose=True)
        with patch.object(package, "ROOT", self.root), patch.object(package, "MO2", self.root / "lane"), patch.object(package, "configure_cao", return_value=self.root / "CAO.exe"):
            package.prepare(self.stage, [first, second, tint, loose], True)
            package.prepare(self.stage, [first, second, tint, loose], True)
        self.assertEqual((self.stage / "packed-input/Elder Souls - FaceGen/meshes/one.nif").read_bytes(), b"face")
        self.assertTrue((self.stage / "packed-input/Elder Souls - FaceGen0/meshes/two.nif").is_file())
        self.assertTrue((self.stage / "packed-input/Elder Souls - FaceGen/textures/one.dds").is_file())
        self.assertTrue((self.stage / package.LOOSE / "meshes/beast.nif").is_file())
        self.assertTrue(json.loads((self.stage / "plan.json").read_text())["sample"])

    def archive(self, name, rows):
        path = self.stage / "packed-input" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_bsa(path, {"ArchiveFlags": 7, "FileFlags": 3},
                  [(r["path"], self.root / r["source"], False) for r in rows])
        return path

    def plan(self, rows):
        package.save(self.stage / "plan.json", {"files": rows})

    def test_verify_reads_decompressed_archive_bytes(self):
        mesh = self.row("meshes/one.nif")
        tint = self.row("textures/one.dds")
        self.plan([mesh, tint])
        self.archive("Elder Souls - FaceGen.bsa", [mesh])
        self.archive("Elder Souls - FaceGen - Textures.bsa", [tint])
        _, archives = package.verify(self.stage)
        self.assertEqual(sum(a["files"] for a in archives), 2)
        self.assertEqual(json.loads((self.stage / "verified.json").read_text())["pairs"], 1)

    def test_verify_rejects_missing_pair(self):
        mesh = self.row("meshes/one.nif")
        self.plan([mesh, self.row("textures/one.dds")])
        self.archive("Elder Souls - FaceGen.bsa", [mesh])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            package.verify(self.stage)

    def test_verify_rejects_changed_data_and_mixed_resource_classes(self):
        tint = self.row("textures/one.dds")
        self.plan([tint])
        self.archive("Elder Souls - FaceGen.bsa", [tint])
        with self.assertRaisesRegex(ValueError, "not separated"):
            package.verify(self.stage)
        path = self.stage / "packed-input/Elder Souls - FaceGen.bsa"
        path.rename(path.with_name("Elder Souls - FaceGen - Textures.bsa"))
        tint["sha256"] = "0" * 64
        self.plan([tint])
        with self.assertRaisesRegex(ValueError, "changed FaceGen"):
            package.verify(self.stage)

    def test_sample_install_refuses_before_writing_lane(self):
        package.save(self.stage / "plan.json", {"instance": "lane", "sample": True, "files": []})
        with patch.object(package, "ROOT", self.root), patch.object(package, "MO2", self.root / "lane"), patch.object(package, "closed"):
            with self.assertRaisesRegex(ValueError, "cannot be installed"):
                package.install(self.stage)
        self.assertFalse((self.root / "lane").exists())


if __name__ == "__main__":
    unittest.main()
