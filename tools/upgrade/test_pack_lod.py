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
        manifest = root / "tools/upgrade/lod_loose_overrides.json"
        pack.chain.save(manifest, {"schema": 1, "files": {}})
        settings = patch.multiple(pack, ROOT=root, LOOSE_MANIFEST=manifest)
        settings.start()
        self.addCleanup(settings.stop)
        source = root / "source"
        source.write_bytes(b"generated LOD bytes")
        archive = root / ("Elder Souls - LOD001 - Textures.bsa" if texture else "Elder Souls - LOD001.bsa")
        pack.write_bsa(archive, {"ArchiveFlags": 7, "FileFlags": 2 if texture else 1}, [(name, source, False)])
        row = {"path": name, "bytes": source.stat().st_size, "sha256": pack.chain.digest(source)}
        info = {"name": archive.name, "sha256": pack.chain.digest(archive), "bytes": archive.stat().st_size}
        plan = {"files": [row], "archives": [info], "retained_loose": {},
                "loose_overrides_manifest": pack.manifest_record()}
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

    def test_verify_keeps_pinned_loose_files_out_of_archives(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = self.fixture(root)
            name = "textures/terrain/generated.dds"
            value = hashlib.sha256(b"retained generated texture").hexdigest()
            pins = {name: value}
            pack.chain.save(pack.LOOSE_MANIFEST, {"schema": 1, "files": pins})
            plan["files"].append({"path": name, "bytes": 26, "sha256": value})
            plan["retained_loose"] = pins
            plan["loose_overrides_manifest"] = pack.manifest_record()
            pack.chain.save(root / "plan.json", plan)
            self.assertEqual(pack.verify(root), plan)
            verified = json.loads((root / "verified.json").read_text())
            self.assertEqual(verified["files"], 1)
            self.assertEqual(verified["retained_loose_files"], 1)
            plan["files"][-1]["sha256"] = "0" * 64
            pack.chain.save(root / "plan.json", plan)
            with self.assertRaisesRegex(ValueError, "pinned loose"):
                pack.verify(root)


    def test_lower_priority_loose_source_requires_pinned_override(self):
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
            stage, manifest = root / "stage", root / "pins.json"
            pack.chain.save(manifest, {"schema": 1, "files": {}})
            with patch.multiple(pack, MO2=mo2, LOOSE_MANIFEST=manifest), patch.multiple(
                    pack.chain, MO2=mo2, GAME=root / "Game", STATE=root / "state"):
                with self.assertRaisesRegex(ValueError, "loose-file shadows"):
                    pack.check_shadows(rows, stage)
                report = json.loads((stage / "unprotected-loose-shadows.json").read_text())
                self.assertEqual(report["profiles"][0]["shadows"][0]["providers"][0]["mod"], "Resource")
                self.assertFalse(report["profiles"][0]["shadows"][0]["providers"][0]["identical"])
                pack.chain.save(manifest, {"schema": 1, "files": {rows[0]["path"]: rows[0]["sha256"]}})
                retained = pack.retained_loose(rows)
                self.assertEqual(pack.check_shadows(pack.packed_rows(rows, retained), stage)["count"], 0)
                rows[0]["sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, "pinned loose"):
                    pack.retained_loose(rows)

    def test_vfs_winners_preserve_provider_bytes_across_hybrid_pack(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2 = root / "MO2"
            output = mo2 / "mods" / pack.chain.OUTPUT_MOD
            resource = mo2 / "mods/Resource"
            profile = mo2 / "profiles/1. Elder Souls"
            profile.mkdir(parents=True)
            pack.chain.write_lines(profile / "modlist.txt",
                                   ["+Map", "+" + pack.chain.OUTPUT_MOD, "+Resource"])
            pack.chain.write_lines(profile / "plugins.txt", ["*Elder Souls - LOD001.esp"])
            pack.chain.write_lines(profile / "loadorder.txt", ["Elder Souls - LOD001.esp"])
            payloads = {"meshes/lod/packed.nif": b"packed", "textures/lod/loose.dds": b"loose",
                        "SKSE/Plugins/test.json": b"{}", "textures/map.dds": b"generated map"}
            for name, data in payloads.items():
                path = output / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            shadow = resource / "textures/lod/loose.dds"
            shadow.parent.mkdir(parents=True)
            shadow.write_bytes(b"wrong source")
            map_file = mo2 / "mods/Map/textures/map.dds"
            map_file.parent.mkdir(parents=True)
            map_file.write_bytes(b"higher priority map")
            (output / "Elder Souls - LOD001.esp").write_bytes(b"loader")
            rows = [{"path": name} for name in payloads]
            with patch.object(pack, "MO2", mo2):
                before = pack.vfs_winners(rows)
                self.assertEqual(before[pack.chain.RELEASE]["textures/map.dds"],
                                 {"mod": "Map", "sha256": hashlib.sha256(b"higher priority map").hexdigest()})
                archive = output / "Elder Souls - LOD001.bsa"
                member = output / "meshes/lod/packed.nif"
                pack.write_bsa(archive, {"ArchiveFlags": 7, "FileFlags": 1},
                               [("meshes/lod/packed.nif", member, False)])
                member.unlink()
                self.assertEqual(pack.vfs_winners(rows), before)
                stage = root / "stage"
                pack.chain.save(stage / "vfs-before.json", before)
                pack.compare_winners(stage, rows)
                (output / "textures/lod/loose.dds").unlink()
                with self.assertRaisesRegex(ValueError, "VFS winners changed"):
                    pack.compare_winners(stage, rows)

    def test_installed_preserves_profiles_without_optional_occlusion(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            receipt = {"archives": [], "generated_plugins": {}, "loaders": [],
                       "retained_loose": {}, "loose_overrides_manifest": {},
                       "profiles": ["Dev - Older"]}
            plan = {"files": [], "retained_loose": {}, "loose_overrides_manifest": {}, "generated_files": []}
            pack.chain.save(root / "plan.json", plan)
            profile = root / "profiles/Dev - Older"
            profile.mkdir(parents=True)
            with patch.multiple(pack, MO2=root, retained_loose=lambda rows: {}, manifest_record=lambda: {},
                                check_shadows=lambda rows, stage: {}, source_rows=lambda: [],
                                compare_winners=lambda stage, rows: None):
                for filename, prefix in (("plugins.txt", "*"), ("loadorder.txt", "")):
                    pack.chain.write_lines(profile / filename, [prefix + "DynDOLOD.esp"])
                pack.chain.save(root / "installed.json", receipt)
                pack.installed(root)
                pack.chain.write_lines(profile / "plugins.txt", ["*Occlusion.esp", "*DynDOLOD.esp"])
                with self.assertRaisesRegex(ValueError, "Occlusion must follow"):
                    pack.installed(root)
                receipt["profiles"] = [pack.chain.RELEASE]
                release = root / "profiles" / pack.chain.RELEASE
                release.mkdir()
                pack.chain.write_lines(release / "plugins.txt", ["*DynDOLOD.esp"])
                pack.chain.save(root / "installed.json", receipt)
                with self.assertRaisesRegex(ValueError, "Occlusion is not active"):
                    pack.installed(root)


if __name__ == "__main__":
    unittest.main()
