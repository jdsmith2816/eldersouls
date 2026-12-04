"""Profile pins, Classic grass defaults, and the winning Vigilant overlay."""

from configparser import ConfigParser
import io
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import apply as upgrade


class ProfilePinTests(unittest.TestCase):
    def test_every_profile_ini_is_pinned_without_dry_run_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.toml"
            manifest.write_text('''[[pin]]
profile = "SkyrimPrefs.ini"
set = { "General.bFreebiesSeen" = 1 }
why = "Already seen"
[[pin]]
profile = "Skyrim.ini"
set = { "General.bAlwaysActive" = 1 }
why = "Test both supported files"
''', encoding="utf-8")
            profiles = root / "profiles"
            for name in ("1. Elder Souls", "Dev - Classic", "Other"):
                profile = profiles / name
                profile.mkdir(parents=True)
                (profile / "modlist.txt").write_text("# fixture\n+Unchanged\n", encoding="utf-8")
                (profile / "Skyrim.ini").write_bytes(b"[General]\r\nbAlwaysActive=0\r\n")
            release = profiles / "1. Elder Souls/SkyrimPrefs.ini"
            release.write_bytes("[General]\r\nbFreebiesSeen=0\r\nsTest=\u00e9\r\n".encode("utf-16"))
            dev = profiles / "Dev - Classic/SkyrimPrefs.ini"
            dev.write_bytes(b"\xef\xbb\xbf[General]\r\nbFreebiesSeen=1\r\n")
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with patch.object(upgrade, "MO2", root), patch.object(upgrade, "MANIFEST", manifest), \
                    patch.object(upgrade, "OVERLAY", root / "empty-overlay"), \
                    patch.object(upgrade, "instance_processes", return_value=[]):
                with patch("sys.argv", ["apply.py", "--dry-run"]), redirect_stdout(io.StringIO()) as out:
                    upgrade.main()
                self.assertIn("1. Elder Souls/SkyrimPrefs.ini: General.bFreebiesSeen=1", out.getvalue())
                self.assertIn("Other/SkyrimPrefs.ini: General.bFreebiesSeen=1", out.getvalue())
                self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})
                with patch("sys.argv", ["apply.py"]), redirect_stdout(io.StringIO()):
                    upgrade.main()
                after = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
                with patch("sys.argv", ["apply.py"]), redirect_stdout(io.StringIO()) as out:
                    upgrade.main()
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(after, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})
            self.assertEqual(release.read_bytes(), "[General]\r\nbFreebiesSeen=1\r\nsTest=\u00e9\r\n".encode("utf-16"))
            self.assertEqual(dev.read_bytes(), before[dev])
            for name in ("1. Elder Souls", "Dev - Classic", "Other"):
                profile = profiles / name
                prefs = ConfigParser()
                prefs.read(profile / "SkyrimPrefs.ini", encoding="utf-16" if name == "1. Elder Souls" else "utf-8-sig")
                self.assertEqual(prefs.getint("General", "bFreebiesSeen"), 1)
                self.assertEqual((profile / "Skyrim.ini").read_bytes(), b"[General]\r\nbAlwaysActive=1\r\n")
                self.assertEqual((profile / "modlist.txt").read_text(), "# fixture\n+Unchanged\n")

    def test_profile_pin_rejects_non_profile_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.toml"
            manifest.write_text('[[pin]]\nprofile = "../outside.ini"\nset = {}\nwhy = "invalid"\n', encoding="utf-8")
            with patch.object(upgrade, "MANIFEST", manifest), self.assertRaises(SystemExit):
                upgrade.load_manifest()

    def test_release_prompt_pin_uses_observed_preference(self):
        manifest = upgrade.load_manifest()
        self.assertIn({"profile": "SkyrimPrefs.ini", "set": {"General.bFreebiesSeen": 1}},
                      [{key: pin[key] for key in ("profile", "set")} for pin in manifest["pin"]])

class PriorityTests(unittest.TestCase):
    def test_only_priority_preserves_other_mods_and_disabled_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = "# fixture\n+Hyrule patch\n+Relics of Hyrule\n+Other\n+Elder Souls - Death\n"
            profiles = root / "profiles"
            for name, death in (("Release", "+"), ("Dev", "+"), ("Disabled", "-")):
                folder = profiles / name
                folder.mkdir(parents=True)
                (folder / "modlist.txt").write_text(
                    original.replace("+Elder Souls - Death", death + "Elder Souls - Death"), encoding="utf-8")
            manifest = {"priority": [{"name": "Elder Souls - Death", "above": "Relics of Hyrule", "why": "Entry warnings"}]}
            before = {p: p.read_bytes() for p in profiles.glob("*/modlist.txt")}
            with patch.object(upgrade, "MO2", root), patch.object(upgrade, "load_manifest", return_value=manifest), \
                    patch.object(upgrade, "instance_processes", return_value=[]), \
                    patch("sys.argv", ["apply.py", "--only", "Elder Souls - Death", "--dry-run"]), \
                    redirect_stdout(io.StringIO()) as output:
                upgrade.main()
                self.assertIn("Elder Souls - Death above Relics of Hyrule", output.getvalue())
                self.assertEqual(before, {p: p.read_bytes() for p in profiles.glob("*/modlist.txt")})
                with patch("sys.argv", ["apply.py", "--only", "Elder Souls - Death"]):
                    upgrade.main()
                after = {p: p.read_bytes() for p in profiles.glob("*/modlist.txt")}
                with patch("sys.argv", ["apply.py", "--only", "Elder Souls - Death"]):
                    upgrade.main()
                self.assertEqual(after, {p: p.read_bytes() for p in profiles.glob("*/modlist.txt")})
            expected = "# fixture\n+Hyrule patch\n+Elder Souls - Death\n+Relics of Hyrule\n+Other\n"
            for name in ("Release", "Dev"):
                self.assertEqual((profiles / name / "modlist.txt").read_text(), expected)
            self.assertEqual((profiles / "Disabled/modlist.txt").read_bytes(), before[profiles / "Disabled/modlist.txt"])

    def test_manifest_death_priority(self):
        entries = upgrade.load_manifest()["priority"]
        self.assertEqual([(entry["name"], entry["above"]) for entry in entries],
                         [("Elder Souls - Death", "Relics of Hyrule")])



class ClassicConfigTests(unittest.TestCase):
    def test_grass_baseline_and_new_policies(self):
        entry = next(mod for mod in upgrade.load_manifest()["mod"] if mod["name"] == "No Grass In Objects (1.6.1170)")
        expected = {
            "GrassConfig.Use-grass-cache": "true", "GrassConfig.Only-load-from-cache": "true",
            "GrassConfig.Overwrite-min-grass-size": "50", "GrassConfig.Ensure-max-grass-types-setting": "15",
            "GrassConfig.Overwrite-grass-distance": "12000", "GrassConfig.Overwrite-grass-fade-range": "6000",
            "GrassConfig.Extend-grass-distance": "true", "GrassConfig.DynDOLOD-Grass-Mode": "1",
            "GrassConfig.Super-dense-grass": "false", "GrassConfig.Super-dense-mode": "8",
            "GrassConfig.Extend-grass-count": "true", "GrassConfig.Global-grass-scale": "1.0",
            "GrassConfig.Only-pregenerate-world-spaces": "", "GrassConfig.Updating-Cache": "false",
            "GrassConfig.Load-from-BSA": "false", "GrassConfig.Profiler-report": "false",
            "GrassConfig.Smooth-grass-placement": "false", "GrassConfig.Threaded-grass-placement": "false",
            "GrassConfig.Collision-preload-grid": "0", "GrassConfig.Overwrite-grass-fade-in-time": "-1",
            "RayCastConfig.Grass-cliffs-enabled": "false", "RayCastConfig.Ray-cast-mode": "0",
            "RayCastConfig.Ray-cast-enabled": "true", "RayCastConfig.Ray-cast-height": "150",
            "RayCastConfig.Ray-cast-depth": "5", "RayCastConfig.Ray-cast-collision-layers": "1 2 13 20 31",
            "RayCastConfig.Ray-cast-ignore-forms": "", "RayCastConfig.Ray-cast-texture-forms": "",
            "RayCastConfig.Ray-cast-ignore-grass-forms": "",
        }
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            with redirect_stdout(io.StringIO()):
                upgrade.apply_pins(entry, target, False)
            ini = ConfigParser()
            ini.read(target / "SKSE/Plugins/GrassControl.ini")
            for key, value in expected.items():
                section, name = key.split(".", 1)
                self.assertEqual(ini.get(section, name), value, key)
            self.assertEqual(ini.get("GrassConfig", "Skip-pregenerate-world-spaces"),
                             "DLC2ApocryphaWorld;DLC01Boneyard;WindhelmPitWorldspace;DLC1ForebearsHoldout;DLC1VampireCastleCourtyard;CWSiegeTestWorld;TestDLC1PlantWorld;TestMeganWorld;TestSnow;JaphetsFollyWorld;FXLightWorldSpace;KarthspireRedoubtWorld;FallowstoneCaveWorldStart;LabyrinthianWorld03;ShadowgreenCavernWorld;CWTestHold;3DNPCGabaniasWorld;SnowThroatWorld;TOKMountainPassWorld;zAoMVigilantWorld;zAoMWitchWorld;zCHColosseumWorld;zCHWasteland;zCHWhaleGraceyardWorld;zCOCursedWorld")

    def test_vigilant_overlay_updates_translation_not_losing_base(self):
        relative = Path("NetScriptFramework/Plugins/CustomSkill.VigPious.config.txt")
        translation = "Custom Skills - VIGILANT - English Translation"
        overlay = upgrade.OVERLAY / translation / relative
        text = overlay.read_text(encoding="utf-8")
        self.assertIn('Name = "Vigilant of Stendarr"', text)
        self.assertIn("Node0.Enable = true", text)
        self.assertFalse((upgrade.OVERLAY / "Custom Skills - VIGILANT" / relative).exists())
        self.assertIn('Description = "Vigilant of Stendarr is trained in fighting the undead, vampires, ghosts and Daedra."', text)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / "mods/Custom Skills - VIGILANT" / relative
            winner = root / "mods" / translation / relative
            base.parent.mkdir(parents=True)
            winner.parent.mkdir(parents=True)
            base.write_bytes(b"losing base must not change")
            winner.write_bytes(text.encode("utf-16"))
            with patch.object(upgrade, "MO2", root), redirect_stdout(io.StringIO()):
                upgrade.apply_overlay(True)
                self.assertEqual(winner.read_bytes(), text.encode("utf-16"))
                upgrade.apply_overlay(False)
            self.assertEqual(base.read_bytes(), b"losing base must not change")
            self.assertEqual(winner.read_bytes(), overlay.read_bytes())
            self.assertEqual(winner.read_text(encoding="utf-8"), text)


class RemoveFileTests(unittest.TestCase):
    def test_named_files_only_dry_run_and_repeated_application(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "mods" / "Fixture"
            folder.mkdir(parents=True)
            target = folder / "nested" / "old.esp"
            target.parent.mkdir()
            target.write_bytes(b"old")
            unrelated = folder / "keep.dds"
            unrelated.write_bytes(b"keep")
            entry = {"mod": "Fixture", "paths": ["nested/old.esp", "absent.dds"], "why": "fixture"}
            with patch.object(upgrade, "MO2", root), redirect_stdout(io.StringIO()) as output:
                upgrade.remove_files(entry, True)
                self.assertTrue(target.exists())
                self.assertIn("remove    Fixture/nested/old.esp", output.getvalue())
                upgrade.remove_files(entry, False)
                upgrade.remove_files(entry, False)
            self.assertFalse(target.exists())
            self.assertEqual(unrelated.read_bytes(), b"keep")

    def test_rejects_escaping_and_nonspecific_paths_before_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "mods" / "Fixture"
            folder.mkdir(parents=True)
            target = folder / "keep.dds"
            target.write_bytes(b"keep")
            for name in ("../outside.dds", str(root / "outside.dds"), ".", "*.dds"):
                with self.subTest(path=name), patch.object(upgrade, "MO2", root):
                    with self.assertRaises(ValueError):
                        upgrade.remove_files({"mod": "Fixture", "paths": ["keep.dds", name]}, False)
                    self.assertTrue(target.exists())

    def test_main_runs_manifest_removals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "mods" / "Fixture"
            folder.mkdir(parents=True)
            target = folder / "old.dds"
            target.write_bytes(b"old")
            manifest = {"remove": [{"mod": "Fixture", "paths": ["old.dds"], "why": "fixture"}]}
            with patch.object(upgrade, "MO2", root), patch.object(upgrade, "load_manifest", return_value=manifest), \
                    patch.object(upgrade, "apply_overlay"), patch.object(upgrade, "instance_processes", return_value=[]), \
                    patch("sys.argv", ["apply.py"]), redirect_stdout(io.StringIO()):
                upgrade.main()
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
