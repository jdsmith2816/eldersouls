"""LOD-chain checks use temporary files. They never open MO2 or delete real output."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lod_chain as lod


def session(body, stamp="2026-12-06 23:00:00", data="test/Data"):
    return f"TexGen starting session {stamp}\nUsing Skyrim Special Edition Data Path: {data}\n{body}\n"


def loaded(*names):
    return "\n".join(f"[00:01] Background Loader: [{name}] File loaded (CRC32:00000000)" for name in names)


class LogTests(unittest.TestCase):
    def test_terrain_requires_the_terrain_plugin_and_all_worlds(self):
        body = loaded("Cathedral Landscapes.esp", lod.TERRAIN_PLUGIN)
        body += "\n[00:00] [Tamriel] Generating Terrain LOD\nLOD generation done."
        with patch.dict(lod.SPEC, worldspaces=["Tamriel"]):
            result = lod.inspect_log(session(body), "terrain", ["Cathedral Landscapes.esp", lod.TERRAIN_PLUGIN])
            self.assertEqual(result["worldspaces"], ["Tamriel"])
            with self.assertRaisesRegex(ValueError, "Worldspaces missing"):
                lod.inspect_log(session(body.replace("[Tamriel]", "[Other]")), "terrain", [])
            with self.assertRaisesRegex(ValueError, "did not load"):
                lod.inspect_log(session(body.replace(lod.TERRAIN_PLUGIN, "Wrong.esm")), "terrain", [lod.TERRAIN_PLUGIN])

    def test_prior_success_does_not_approve_an_incomplete_latest_session(self):
        old = session("TexGen completed successfully", "2026-12-03 01:00:00")
        with self.assertRaisesRegex(ValueError, "Missing completion"):
            lod.inspect_log(old + session("Loading"), "texgen", [])

    def test_latest_session_supplies_the_data_path(self):
        text = session("TexGen completed successfully", data="old/Data")
        text += session("TexGen completed successfully", data="new/Data")
        self.assertEqual(lod.inspect_log(text, "texgen", [])["data_path"], "new/Data")

    def test_texgen_rejects_generation_only_and_old_output_plugins(self):
        for plugin in (lod.TERRAIN_PLUGIN, "DynDOLOD.esm", "Occlusion.esp", "DynDOLOD012345.esp"):
            with self.subTest(plugin=plugin), self.assertRaisesRegex(ValueError, "incorrect"):
                lod.inspect_log(session(loaded(plugin) + "\nTexGen completed successfully"), "texgen", [])

    def test_dyndolod_requires_occlusion_and_saved_plugins(self):
        body = "generated object LOD for Tamriel successfully\nDynDOLOD plugins generated successfully"
        with patch.dict(lod.SPEC, worldspaces=["Tamriel"]):
            with self.assertRaisesRegex(ValueError, "Occlusion did not complete"):
                lod.inspect_log(session(body), "dyndolod", [])
            body += "\nOcclusion.esp completed successfully"
            with self.assertRaisesRegex(ValueError, "not saved"):
                lod.inspect_log(session(body), "dyndolod", [])
            for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
                body += "\nSaving output/" + name
            self.assertEqual(lod.inspect_log(session(body), "dyndolod", [])["worldspaces"], ["Tamriel"])

    def test_diagnostics_are_retained_for_review(self):
        report = lod.inspect_log(session("Warning: missing mesh\nTexGen completed successfully"), "texgen", [])
        self.assertEqual(report["diagnostics"], ["Warning: missing mesh"])


class PhaseTests(unittest.TestCase):
    def test_generation_only_inputs_switch_together_without_implicit_master_entries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2, state, source = root / "MO2", root / "state", root / "resource"
            profile = mo2 / "profiles" / lod.RELEASE
            profile.mkdir(parents=True)
            terrain = mo2 / "mods" / lod.TERRAIN_MOD / lod.TERRAIN_PLUGIN
            terrain.parent.mkdir(parents=True)
            terrain.write_bytes(b"terrain")
            texture = source / "textures" / "landscape" / "ground.dds"
            texture.parent.mkdir(parents=True)
            texture.write_bytes(b"resource")
            original = {
                "modlist.txt": ["# MO2", "+" + lod.OUTPUT_MOD, "-" + lod.TERRAIN_MOD],
                "plugins.txt": ["# implicit official masters", "*Source.esp", "*DynDOLOD.esp", "*Elder Souls - LOD001.esp"],
                "loadorder.txt": ["# MO2", "Skyrim.esm", "Dragonborn.esm", "Source.esp", "DynDOLOD.esp"],
            }
            for name, lines in original.items():
                lod.write_lines(profile / name, lines)
            spec = {"resource_files": {"textures/landscape/ground.dds": lod.digest(texture)},
                    "terrain_plugin_sha256": lod.digest(terrain)}
            with patch.multiple(lod, MO2=mo2, STATE=state, SPEC=spec), patch.object(
                    lod, "closed"), patch.object(lod, "run_receipt"), patch("install_tools.update_executables"):
                lod.stage("terrain", source)
                staged = mo2 / "profiles" / lod.PROFILE
                self.assertEqual(lod.read_lines(staged / "plugins.txt")[1], "*" + lod.TERRAIN_PLUGIN)
                self.assertEqual(lod.read_lines(staged / "loadorder.txt")[3], lod.TERRAIN_PLUGIN)
                self.assertIn("+" + lod.RESOURCE_MOD, lod.read_lines(staged / "modlist.txt"))
                self.assertNotIn("*Elder Souls - LOD001.esp", lod.read_lines(staged / "plugins.txt"))
                (state / "terrain-verified.json").write_text("{}")
                lod.stage("texgen", source)
                self.assertNotIn("*" + lod.TERRAIN_PLUGIN, lod.read_lines(staged / "plugins.txt"))
                self.assertIn("-" + lod.RESOURCE_MOD, lod.read_lines(staged / "modlist.txt"))
                self.assertIn("-" + lod.TERRAIN_MOD, lod.read_lines(staged / "modlist.txt"))
                self.assertIn("+" + lod.OUTPUT_MOD, lod.read_lines(staged / "modlist.txt"))
            for name, lines in original.items():
                self.assertEqual(lod.read_lines(profile / name), lines)


class DeletionTests(unittest.TestCase):
    def test_clean_preserves_grass_metadata_and_unrelated_mods(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2, outputs, state = root / "MO2", root / "Outputs" / "LOD", root / "state"
            grass = mo2 / "mods" / "Elder Souls - Grass Cache" / "Grass" / "Tamriel.cgid"
            grass.parent.mkdir(parents=True)
            grass.write_bytes(b"accepted cache")
            mod = mo2 / "mods" / lod.OUTPUT_MOD
            mod.mkdir()
            (mod / "meta.ini").write_bytes(b"keep")
            (mod / "Occlusion.esp").write_bytes(b"old output")
            untouched = mo2 / "mods" / "Unrelated" / "mesh.nif"
            untouched.parent.mkdir()
            untouched.write_bytes(b"source")
            profile = mo2 / "profiles" / lod.RELEASE
            profile.mkdir(parents=True)
            for name in lod.FILES:
                (profile / name).write_bytes(b"unchanged\r\n")
            for name in ("xLODGen", "TexGen", "DynDOLOD", "xLODGen-tamriel-before"):
                folder = outputs / name
                folder.mkdir(parents=True)
                (folder / "old.dds").write_bytes(b"stale")
            with patch.multiple(lod, ROOT=root, MO2=mo2, OUTPUTS=outputs, STATE=state), patch.object(lod, "closed"):
                lod.clean()
                self.assertEqual(grass.read_bytes(), b"accepted cache")
                self.assertEqual((mod / "meta.ini").read_bytes(), b"keep")
                self.assertFalse((mod / "Occlusion.esp").exists())
                self.assertEqual(untouched.read_bytes(), b"source")
                self.assertFalse((outputs / "xLODGen-tamriel-before").exists())
                self.assertTrue(all(not list((outputs / name).iterdir()) for name in ("xLODGen", "TexGen", "DynDOLOD")))
                with self.assertRaisesRegex(ValueError, "Existing run receipt"):
                    lod.clean()
            receipt = json.loads((state / "run.json").read_text())
            self.assertEqual(receipt["grass"], {"Tamriel.cgid": lod.digest(grass)})


if __name__ == "__main__":
    unittest.main()
