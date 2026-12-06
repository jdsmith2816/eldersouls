"""Temporary BSA roundtrips. No generator or installed mod is touched."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack_lod as pack


class LodBsaTests(unittest.TestCase):
    def test_raw_budget_splits_before_the_limit(self):
        rows = [{"path": "one", "bytes": 7}, {"path": "two", "bytes": 4}, {"path": "three", "bytes": 2}]
        self.assertEqual(pack.partitions(rows, 10), [rows[:1], rows[1:]])
        with self.assertRaisesRegex(ValueError, "Single LOD file"):
            pack.partitions(rows, 6)

    def fixture(self, root, texture=False):
        name = "textures/terrain/tamriel/tamriel.dds" if texture else "meshes/terrain/tamriel/tamriel.btr"
        source = root / "source"
        source.write_bytes(b"generated LOD bytes")
        archive = root / ("Elder Souls - LOD001 - Textures.bsa" if texture else "Elder Souls - LOD001.bsa")
        pack.write_bsa(archive, {"ArchiveFlags": 7, "FileFlags": 2 if texture else 1}, [(name, source, False)])
        row = {"path": name, "bytes": source.stat().st_size, "sha256": pack.chain.digest(source)}
        info = {"name": archive.name, "sha256": pack.chain.digest(archive), "bytes": archive.stat().st_size}
        plan = {"files": [row], "archives": [info]}
        pack.chain.save(root / "plan.json", plan)
        return plan

    def test_verify_decompresses_and_hashes_every_member(self):
        for texture in (False, True):
            with self.subTest(texture=texture), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                plan = self.fixture(root, texture)
                self.assertEqual(pack.verify(root), plan)
                self.assertEqual(json.loads((root / "verified.json").read_text())["files"], 1)

    def test_verify_rejects_changed_member_or_oversized_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = self.fixture(root)
            with patch.object(pack, "MAX_BYTES", 1), self.assertRaisesRegex(ValueError, "Oversized"):
                pack.verify(root)
            plan["files"][0]["sha256"] = hashlib.sha256(b"other bytes").hexdigest()
            pack.chain.save(root / "plan.json", plan)
            with self.assertRaisesRegex(ValueError, "bytes changed"):
                pack.verify(root)

    def test_verify_rejects_missing_members(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = self.fixture(root)
            plan["files"].append({"path": "meshes/missing.bto", "bytes": 1, "sha256": "0" * 64})
            pack.chain.save(root / "plan.json", plan)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                pack.verify(root)


    def test_lower_priority_loose_source_still_requires_review(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2 = root / "MO2"
            source = mo2 / "mods/Resource/textures/lod/one.dds"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"source")
            profile = mo2 / "profiles/1. Elder Souls"
            profile.mkdir(parents=True)
            pack.chain.write_lines(profile / "modlist.txt", ["+" + pack.chain.OUTPUT_MOD, "+Resource"])
            rows = [{"path": "textures/lod/one.dds", "bytes": 9,
                     "sha256": hashlib.sha256(b"generated").hexdigest()}]
            stage, approval = root / "stage", root / "approval.json"
            with patch.object(pack, "MO2", mo2), patch.multiple(
                    pack.chain, MO2=mo2, GAME=root / "Game", STATE=root / "state"):
                with self.assertRaisesRegex(ValueError, "loose-file shadows"):
                    pack.check_shadows(rows, stage, None)
                report = json.loads((stage / "loose-shadows.json").read_text())
                self.assertEqual(report["profiles"][0]["shadows"][0]["providers"][0]["mod"], "Resource")
                self.assertFalse(report["profiles"][0]["shadows"][0]["providers"][0]["identical"])
                pack.chain.save(approval, {"fingerprint": report["fingerprint"], "approved": True,
                                          "reason": "Fixture review of the intentional source winner"})
                self.assertEqual(pack.check_shadows(rows, stage, approval)["count"], 1)
                source.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "loose-file shadows"):
                    pack.check_shadows(rows, stage, approval)


if __name__ == "__main__":
    unittest.main()
