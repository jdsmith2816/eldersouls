"""Development profiles preserve Classic's selected mods and existing saves."""

import configparser
from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dev_profiles


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.instance = self.root / "MO2"
        self.release = self.instance / "profiles/1. Elder Souls"
        self.profile = self.instance / "profiles/Dev - Classic"
        self.modlist = (
            "# fixture\n+Selected successor\n+MiscFix\n+Better Stealing\n+Gameplay Tweaks\n"
            "-Disabled by release\n-DevBench (dev only)\n+Elder Souls Recreations (dev)\n-Elder Souls Dev Window (dev)\n"
        )
        self.put(self.release / "modlist.txt", self.modlist)
        self.put(self.release / "plugins.txt", "*SamePlugins.esp\n")
        self.put(self.release / "loadorder.txt", "SamePlugins.esp\n")
        self.put(self.release / "settings.ini", "LocalSaves=true\nLocalSettings=true\n")
        self.put(self.release / "Skyrim.ini", "[Papyrus]\nbEnableLogging=0\nbEnableTrace = 0\nbLoadDebugInformation=0\n\n[Other]\nKeep=1\n")
        self.put(self.release / "SkyrimPrefs.ini", "[General]\nbFreebiesSeen=1\n")
        self.put(self.release / "modlist.txt.2026-backup", "do not copy")
        self.put(self.release / "saves/release.ess", "release save")
        self.put(self.release / "saves/release.skse", "release cosave")
        self.put(self.profile / "saves/release.ess", "existing dev save")
        self.put(self.profile / "saves/dev.skse", "existing dev cosave")
        original = self.root / "lanes/original/profiles/Dev - Original/saves"
        self.put(original / "imported.ess", "original save")
        self.put(original / "imported.skse", "original cosave")
        self.put(original / "release.ess", "must not overwrite")
        self.put(original / "ignore.txt", "not a save")
        self.put(self.instance / "mods" / dev_profiles.DISPLAY_TWEAKS,
                 "[Render]\nBorderlessUpscale=true\nResolution=1920x1080\nLockCursor=true\nOther=unchanged\n")
        self.helper = self.instance / "mods" / dev_profiles.WINDOW_MOD / "SKSE/Plugins/ExistingDevHelper.dll"
        self.put(self.helper, "keep native dev helper")
        self.enterContext(patch.object(dev_profiles, "ROOT", self.root))
        self.enterContext(patch.object(dev_profiles, "MO2", self.instance))
        self.enterContext(patch.object(dev_profiles, "RELEASE", self.release))
        self.running = self.enterContext(patch.object(dev_profiles, "instance_processes", return_value=[]))

    @staticmethod
    def put(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_classic_matches_release_except_dev_tools_and_keeps_saves(self):
        release_before = {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()}
        with patch("sys.argv", ["dev_profiles.py", "--classic"]), \
                patch.object(dev_profiles, "build_dev_mod", side_effect=AssertionError("Classic must not build aggregate")), \
                redirect_stdout(io.StringIO()):
            dev_profiles.main()
            dev_profiles.main()
        self.assertEqual((self.profile / "modlist.txt").read_text(),
                         "# fixture\n+DevBench (dev only)\n+Elder Souls Dev Window (dev)\n"
                         "+Selected successor\n+MiscFix\n+Better Stealing\n+Gameplay Tweaks\n-Disabled by release\n")
        for name in ("plugins.txt", "loadorder.txt", "settings.ini", "SkyrimPrefs.ini"):
            self.assertEqual((self.profile / name).read_bytes(), (self.release / name).read_bytes())
        self.assertEqual((self.profile / "Skyrim.ini").read_text(),
                         "[Papyrus]\nbEnableLogging=1\nbEnableTrace=1\nbLoadDebugInformation=1\n\n[Other]\nKeep=1\n\n[General]\nbAlwaysActive=1\n")
        self.assertFalse((self.profile / "modlist.txt.2026-backup").exists())
        self.assertEqual({p.name: p.read_text() for p in (self.profile / "saves").iterdir()}, {
            "release.ess": "existing dev save", "release.skse": "release cosave", "dev.skse": "existing dev cosave",
            "imported.ess": "original save", "imported.skse": "original cosave",
        })
        self.assertEqual(release_before, {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()})
        self.assertFalse((self.instance / "mods" / dev_profiles.DEV_MOD).exists())
        self.assertFalse((self.instance / "profiles/Dev - Original").exists())
        self.assertFalse((self.instance / "profiles/Dev - Recreation").exists())
        window = self.instance / "mods" / dev_profiles.WINDOW_MOD / "SKSE/Plugins/SSEDisplayTweaks.ini"
        self.assertEqual(window.read_text(),
                         "[Render]\nBorderlessUpscale=false\nResolution=1280x720\nLockCursor=false\nOther=unchanged\n")
        self.assertEqual(self.helper.read_text(), "keep native dev helper")
        self.assertEqual((self.instance / "plugins/es_profile_logs.py").read_bytes(),
                         (Path(dev_profiles.__file__).parent / "mo2/es_profile_logs.py").read_bytes())

    def test_debug_viewer_is_confined_to_dedicated_profile(self):
        for mod, files in {
            "Debug Menu (dev only)": ("Interface/DebugMenu.swf", "Interface/DrawMenu.swf", "DebugMenu.esp"),
            "Debug Menu Harness (dev only)": ("SKSE/Plugins/DebugMenu.dll", "Scripts/DebugMenuHarness.pex"),
            "MCM Helper (dev only)": ("SKSE/Plugins/MCMHelper.dll", "MCMHelper.esp"),
        }.items():
            for file in files:
                self.put(self.instance / "mods" / mod / file, "fixture")
        dev_profiles.make_profile("Dev - Classic", recreation=False, classic=True)
        baseline = {p: p.read_bytes() for p in self.profile.rglob("*") if p.is_file()}
        release = {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()}
        dev_profiles.make_debug_profile()
        dedicated = self.instance / "profiles/Dev - Debug Menu"
        for mod in dev_profiles.DEBUG_MODS:
            self.assertNotIn(mod, (self.profile / "modlist.txt").read_text())
            self.assertIn("+" + mod + "\n", (dedicated / "modlist.txt").read_text())
        self.assertEqual((dedicated / "plugins.txt").read_text(),
                         "*SamePlugins.esp\n*MCMHelper.esp\n*DebugMenu.esp\n")
        self.assertEqual(baseline, {p: p.read_bytes() for p in self.profile.rglob("*") if p.is_file()})
        self.assertEqual(release, {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()})
        self.assertFalse((dedicated / "saves").exists())

    def test_dedicated_profile_requires_the_complete_viewer_mod_set(self):
        for mod in dev_profiles.DEBUG_MODS:
            (self.instance / "mods" / mod).mkdir(parents=True)
        with self.assertRaises(ValueError):
            dev_profiles.make_debug_profile()
        self.assertFalse((self.instance / "profiles/Dev - Debug Menu").exists())

    def test_classic_gets_the_built_watch_and_the_legacy_profiles_never_do(self):
        dist = self.root / "plugins/dist"
        self.put(dist / "ElderSoulsVMWatch/SKSE/Plugins/ElderSoulsVMWatch.dll", "watch build 1")
        self.put(dist / "ElderSoulsMenuCamera/SKSE/Plugins/ElderSoulsMenuCamera.dll", "diorama camera")
        self.put(dist / "MiscFix/SKSE/Plugins/MiscFix.dll", "recreation")
        self.put(self.instance / "mods/Better Stealing/NetScriptFramework/Plugins/BetterStealing.config.txt", "config")
        watch = self.instance / "mods" / dev_profiles.WATCH_MOD
        self.put(watch / "SKSE/Plugins/Stale.dll", "left by an older build")
        self.put(self.release / "modlist.txt", self.modlist + "+" + dev_profiles.WATCH_MOD + "\n")
        release_before = {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()}
        with patch("sys.argv", ["dev_profiles.py", "--classic"]), redirect_stdout(io.StringIO()):
            dev_profiles.main()
            dev_profiles.main()
        self.assertEqual((self.profile / "modlist.txt").read_text().splitlines()[1:4],
                         ["+DevBench (dev only)", "+Elder Souls Dev Window (dev)", "+Elder Souls VM Watch (dev)"])
        self.assertEqual((self.profile / "modlist.txt").read_text().count(dev_profiles.WATCH_MOD), 1)
        self.assertEqual({p.relative_to(watch).as_posix() for p in watch.rglob("*") if p.is_file()},
                         {"meta.ini", "SKSE/Plugins/ElderSoulsVMWatch.dll", "SKSE/Plugins/ElderSoulsVMWatch.ini"})
        settings = configparser.ConfigParser()
        settings.read(watch / "SKSE/Plugins/ElderSoulsVMWatch.ini")
        dumps = Path(settings.get("Watch", "DumpDirectory"))
        self.assertEqual(dumps, self.root / ".scratch/vm-watch/dumps")
        self.assertTrue(dumps.is_dir())
        self.assertEqual(release_before, {p: p.read_bytes() for p in self.release.rglob("*") if p.is_file()})

        with patch("sys.argv", ["dev_profiles.py"]), redirect_stdout(io.StringIO()):
            dev_profiles.main()
        aggregate = self.instance / "mods" / dev_profiles.DEV_MOD
        self.assertTrue((aggregate / "SKSE/Plugins/MiscFix.dll").is_file())
        self.assertFalse((aggregate / "SKSE/Plugins/ElderSoulsVMWatch.dll").exists())
        self.assertFalse((aggregate / "SKSE/Plugins/ElderSoulsMenuCamera.dll").exists())
        for name in ("Dev - Original", "Dev - Recreation"):
            self.assertNotIn(dev_profiles.WATCH_MOD, (self.instance / "profiles" / name / "modlist.txt").read_text())

    def test_classic_without_a_watch_build_removes_the_watch_mod(self):
        watch = self.instance / "mods" / dev_profiles.WATCH_MOD
        self.put(watch / "SKSE/Plugins/ElderSoulsVMWatch.dll", "a build that plugins/dist no longer holds")
        with patch("sys.argv", ["dev_profiles.py", "--classic"]), redirect_stdout(io.StringIO()):
            dev_profiles.main()
        self.assertFalse(watch.exists())
        self.assertNotIn(dev_profiles.WATCH_MOD, (self.profile / "modlist.txt").read_text())

    def test_stale_log_plugin_is_replaced(self):
        self.put(self.instance / "plugins/es_profile_logs.py", "an older build")
        with patch("sys.argv", ["dev_profiles.py", "--classic"]), redirect_stdout(io.StringIO()):
            dev_profiles.main()
        self.assertEqual((self.instance / "plugins/es_profile_logs.py").read_bytes(),
                         (Path(dev_profiles.__file__).parent / "mo2/es_profile_logs.py").read_bytes())

    def test_all_dev_profiles_pin_always_active_without_changing_release(self):
        profiles = (
            ("Dev - Classic", False, True),
            ("Dev - Original", False, False),
            ("Dev - Recreation", True, False),
        )
        for name, recreation, classic in profiles:
            for general in ("", "[General]\n", "[General]\nbAlwaysActive = 0\n", "[General]\nbAlwaysActive=1\n"):
                with self.subTest(profile=name, general=general):
                    source = general + "\n[Other]\nbAlwaysActive=0\nKeep=1\n"
                    self.put(self.release / "Skyrim.ini", source)
                    dev_profiles.make_profile(name, recreation, classic)
                    dev_profiles.make_profile(name, recreation, classic)
                    generated = self.instance / "profiles" / name / "Skyrim.ini"
                    settings = configparser.ConfigParser()
                    settings.read_string(generated.read_text())
                    self.assertTrue(settings.getboolean("General", "bAlwaysActive"))
                    self.assertFalse(settings.getboolean("Other", "bAlwaysActive"))
                    self.assertEqual(settings.get("Other", "Keep"), "1")
                    self.assertEqual((self.release / "Skyrim.ini").read_text(), source)

    def test_running_instance_refuses_before_writes(self):
        self.running.return_value = [{"Name": "ModOrganizer.exe", "ProcessId": 1, "ExecutablePath": None}]
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with patch("sys.argv", ["dev_profiles.py", "--classic"]), self.assertRaises(SystemExit):
            dev_profiles.main()
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_legacy_modes_still_select_originals_and_recreations(self):
        dev_profiles.make_profile("Dev - Original", recreation=False)
        dev_profiles.make_profile("Dev - Recreation", recreation=True)
        original = (self.instance / "profiles/Dev - Original/modlist.txt").read_text()
        recreation = (self.instance / "profiles/Dev - Recreation/modlist.txt").read_text()
        self.assertIn("+MiscFix\n+Better Stealing\n+Gameplay Tweaks\n", original)
        self.assertNotIn("Elder Souls Recreations (dev)", original)
        self.assertIn("+Elder Souls Recreations (dev)", recreation)
        self.assertIn("-MiscFix\n-Better Stealing\n-Gameplay Tweaks\n", recreation)


if __name__ == "__main__":
    unittest.main()
