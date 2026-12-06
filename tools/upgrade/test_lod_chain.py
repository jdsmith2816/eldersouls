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
        body += "\n" + "\n".join(f"[LOD{level}] Build diffuse: Gamma: 1.0" for level in (4, 8, 16, 32))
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


class InputGuardTests(unittest.TestCase):
    def test_closed_uses_the_shared_mo2_slot_not_isolated_flat_games(self):
        with patch.object(lod, "slot_processes", return_value=[]) as processes, patch.object(
                lod.subprocess, "run", return_value=lod.subprocess.CompletedProcess([], 0, stdout="[]")):
            lod.closed()
            processes.assert_called_once_with(lod.MO2)
        with patch.object(lod, "slot_processes", return_value=[{"Name": "ModOrganizer.exe"}]):
            with self.assertRaisesRegex(ValueError, "Close MO2"):
                lod.closed()

    def test_virtual_header_uses_real_reads_not_fast_file_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugin = Path(temporary) / "SSE-Terrain-Tamriel.esm"
            plugin.write_bytes(b"TES4fixture")
            with patch.object(Path, "is_file", return_value=False):
                self.assertEqual(lod.virtual_header(plugin), b"TES4")
                self.assertIsNone(lod.virtual_header(plugin.with_name("absent.esm")))

    def test_generation_pins_ignore_only_inactive_normalization(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile = Path(temporary)
            lod.write_lines(profile / "modlist.txt", ["# staged", "+low", "-disabled", "+high"])
            lod.write_lines(profile / "plugins.txt", ["# staged", "*A.esm", "missing.esp", "*B.esp"])
            lod.write_lines(profile / "loadorder.txt", ["Skyrim.esm", "A.esm", "missing.esp", "B.esp"])
            expected, raw = lod.generation_inputs(profile), lod.profile_hashes(profile)
            lod.write_lines(profile / "modlist.txt", ["# MO2", "-newly discovered", "+low", "+high"])
            lod.write_lines(profile / "plugins.txt", ["# MO2", "*A.esm", "*B.esp"])
            lod.write_lines(profile / "loadorder.txt", ["Skyrim.esm", "A.esm", "B.esp"])
            self.assertEqual(lod.generation_inputs(profile), expected)
            self.assertNotEqual(lod.profile_hashes(profile), raw)
            lod.write_lines(profile / "modlist.txt", ["+high", "+low"])
            self.assertNotEqual(lod.generation_inputs(profile), expected)
            lod.write_lines(profile / "modlist.txt", ["+low", "+high"])
            lod.write_lines(profile / "plugins.txt", ["*B.esp", "*A.esm"])
            self.assertNotEqual(lod.generation_inputs(profile), expected)

    def test_hidden_probe_failure_has_a_persistent_error_report(self):
        def fail():
            raise ValueError("invalid input")

        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            with patch.object(lod, "STATE", state), self.assertRaisesRegex(ValueError, "invalid input"):
                lod.run_probe("terrain", fail)
            self.assertEqual(json.loads((state / "terrain-probe-error.json").read_text())["error"], "invalid input")

    def test_overwrite_lod_is_listed_and_blocks_clean_and_probe(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2, game, state = root / "MO2", root / "Game", root / "state"
            stale = mo2 / "overwrite/textures/terrain/lodgen/old.dds"
            stale.parent.mkdir(parents=True)
            stale.write_bytes(b"stale")
            harmless = mo2 / "overwrite/SKSE/debug.log"
            harmless.parent.mkdir(parents=True)
            harmless.write_bytes(b"log")
            with patch.multiple(lod, MO2=mo2, GAME=game, STATE=state), patch.object(
                    lod, "closed"), patch.object(lod, "run_receipt"):
                hazards = lod.input_hazards()
                self.assertEqual([row["path"] for row in hazards["overwrite_lod"]], ["textures/terrain/lodgen/old.dds"])
                with self.assertRaisesRegex(ValueError, "overwrite"):
                    lod.clean()
                with self.assertRaisesRegex(ValueError, "overwrite"):
                    lod.probe("terrain")
            self.assertEqual(stale.read_bytes(), b"stale")

    def test_only_present_ccc_masters_are_automatic_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            game = root / "Game"
            (game / "Data").mkdir(parents=True)
            (game / "Skyrim.ccc").write_text("Present.esl\nAbsent.esl\n")
            (game / "Data/Present.esl").write_bytes(b"plugin")
            with patch.multiple(lod, MO2=root / "MO2", GAME=game, STATE=root / "state"):
                self.assertEqual(lod.input_hazards()["automatic_masters"], ["Present.esl"])
                with self.assertRaisesRegex(ValueError, "automatic masters"):
                    lod.require_clean_inputs()

    def test_finish_keeps_implicit_extension_masters_before_dyndolod(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2, outputs, state = root / "MO2", root / "Outputs", root / "state"
            source = mo2 / "mods/Source"
            source.mkdir(parents=True)
            names = [("Implicit.esm", 0), ("Light.esl", 0), ("Flagged.esp", 1), ("Normal.esp", 0)]
            for name, flags in names:
                (source / name).write_bytes(b"TES4" + bytes(4) + flags.to_bytes(4, "little"))
            output = mo2 / "mods" / lod.OUTPUT_MOD
            output.mkdir()
            (outputs / "DynDOLOD").mkdir(parents=True)
            for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
                (output / name).write_bytes(b"generated")
                (outputs / "DynDOLOD" / name).write_bytes(b"generated")
            profile = mo2 / "profiles" / lod.RELEASE
            profile.mkdir(parents=True)
            lod.write_lines(profile / "modlist.txt", ["+" + lod.OUTPUT_MOD, "+Source"])
            for filename, prefix in (("plugins.txt", "*"), ("loadorder.txt", "")):
                lod.write_lines(profile / filename, [prefix + name for name, _ in names])
            state.mkdir()
            (state / "grass-verified.json").write_text("{}")
            for phase in lod.PHASES:
                (state / f"{phase}-verified.json").write_text("{}")
            with patch.multiple(lod, MO2=mo2, OUTPUTS=outputs, STATE=state), patch.object(
                    lod, "closed"), patch.object(lod, "run_receipt", return_value={
                        "grass": {}, "grass_regeneration": {"worlds": lod.SPEC["grass_worlds"]}}):
                lod.finish()
            ordered = lod.read_lines(profile / "loadorder.txt")
            self.assertEqual(ordered[:5], ["Implicit.esm", "Light.esl", "Flagged.esp", "DynDOLOD.esm", "Normal.esp"])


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
            settings = mo2 / "tools/xLODGen/SSELODGen.ini"
            settings.parent.mkdir(parents=True)
            settings.write_text("[SSE LOD Options]\nTerrainGammaLOD4=1.25\n")
            texture = source / "textures" / "landscape" / "ground.dds"
            texture.parent.mkdir(parents=True)
            texture.write_bytes(b"resource")
            later = mo2 / "mods/Later Landscape/textures/landscape/ground.dds"
            later.parent.mkdir(parents=True)
            later.write_bytes(b"later landscape")
            resource_mod = "(TEMP) Cathedral Landscapes - xLODGen"
            original = {
                "modlist.txt": ["# MO2", "+" + lod.OUTPUT_MOD, "-" + lod.TERRAIN_MOD, "+Later Landscape", "+Cathedral Landscapes"],
                "plugins.txt": ["# implicit official masters", "*Source.esp", "*DynDOLOD.esp", "*Elder Souls - LOD001.esp"],
                "loadorder.txt": ["# MO2", "Skyrim.esm", "Dragonborn.esm", "Source.esp", "DynDOLOD.esp"],
            }
            for name, lines in original.items():
                lod.write_lines(profile / name, lines)
            spec = {"terrain_gamma": 1.0, "resources": [{"mod": resource_mod, "after": "Cathedral Landscapes",
                     "source": str(source), "files": {"textures/landscape/ground.dds": lod.digest(texture)}}],
                    "terrain_plugin_sha256": lod.digest(terrain)}
            with patch.multiple(lod, MO2=mo2, GAME=root / "Game", STATE=state, SPEC=spec), patch.object(
                    lod, "closed"), patch.object(lod, "run_receipt"), patch("install_tools.update_executables"):
                lod.stage("terrain", {resource_mod: source})
                staged = mo2 / "profiles" / lod.PROFILE
                self.assertEqual(lod.read_lines(staged / "plugins.txt")[1], "*" + lod.TERRAIN_PLUGIN)
                self.assertEqual(lod.read_lines(staged / "loadorder.txt")[3], lod.TERRAIN_PLUGIN)
                self.assertIn("+" + resource_mod, lod.read_lines(staged / "modlist.txt"))
                staged_mods = lod.read_lines(staged / "modlist.txt")
                self.assertEqual(staged_mods.index("+" + resource_mod) + 1, staged_mods.index("+Cathedral Landscapes"))
                prepared = json.loads((state / "terrain-prepared.json").read_text())
                self.assertEqual(prepared["terrain_resources"]["textures/landscape/ground.dds"]["mod"], "Later Landscape")
                self.assertNotIn("*Elder Souls - LOD001.esp", lod.read_lines(staged / "plugins.txt"))
                (state / "terrain-verified.json").write_text("{}")
                lod.stage("texgen", {resource_mod: source})
                self.assertNotIn("*" + lod.TERRAIN_PLUGIN, lod.read_lines(staged / "plugins.txt"))
                self.assertIn("-" + resource_mod, lod.read_lines(staged / "modlist.txt"))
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
