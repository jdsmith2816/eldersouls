"""Debug viewer defaults and background control requests."""
import configparser
from pathlib import Path
import tempfile
import unittest
import tomllib
from unittest.mock import patch

import debug_menu


class DebugMenuTests(unittest.TestCase):
    def test_settings_use_runtime_navmesh_and_selected_collisions(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            path = debug_menu.write_settings(data, navmesh=True, collision=True, boxes=True)
            ini = configparser.ConfigParser()
            ini.read(path)
            self.assertEqual(path.relative_to(data).as_posix(), "MCM/Settings/DebugMenu.ini")
            for key in ("bShowNavmeshOnMenuOpen", "bShowCollisionsOnMenuOpen", "bShowCollisionMarkersOnMenuOpen"):
                self.assertTrue(ini.getboolean("Main", key))
            self.assertEqual(ini.getint("Main", "uNavmeshDisplayMode"), 0)
            self.assertEqual(ini.getint("Main", "uCollisionDisplayMode"), 1)
            self.assertFalse(ini.getboolean("Main", "bShowOcclusionOnMenuOpen"))
            before = path.read_bytes()
            debug_menu.write_settings(data, navmesh=True, collision=True, boxes=True)
            self.assertEqual(path.read_bytes(), before)

    def test_settings_disable_draw_defaults_and_preserve_other_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            path = data / "MCM/Settings/DebugMenu.ini"
            path.parent.mkdir(parents=True)
            path.write_text("[Main]\nbShowNavmeshOnMenuOpen=1\nfNavmeshRange=1200\n[Colors]\nuNavmeshColor=123\n")
            debug_menu.write_settings(data)
            ini = configparser.ConfigParser()
            ini.read(path)
            for key in ("bShowNavmeshOnMenuOpen", "bShowCollisionsOnMenuOpen", "bShowBoxesOnMenuOpen"):
                self.assertFalse(ini.getboolean("Main", key))
            self.assertEqual(ini.getint("Main", "fNavmeshRange"), 1200)
            self.assertEqual(ini.getint("Colors", "uNavmeshColor"), 123)

    def test_live_controls_only_use_papyrus_globals(self):
        with patch.object(debug_menu, "call", return_value={"called": True}) as call:
            debug_menu.navmesh(True, port=8922)
            debug_menu.navmesh(True, port=8922, runtime=False, radius=1000)
            debug_menu.boxes(True, port=8922)
            debug_menu.collision(True, port=8922, refs=["0x123", "0x456"])
            debug_menu.collision(True, port=8922, in_range=True, radius=500)
            debug_menu.cell_borders(True, port=8922, quads=True)
            debug_menu.off(port=8922)
        requests = [item.args[1] for item in call.call_args_list]
        self.assertTrue(all(item.args[0] == "papyrus" and item.kwargs["port"] == 8922 for item in call.call_args_list))
        self.assertTrue(all(req["script"] == "DebugMenuHarness" and req["action"] == "call" for req in requests))
        self.assertEqual(requests[0]["args"], [True, True, 2500.0])
        self.assertEqual(requests[1]["args"], [True, False, 1000.0])
        self.assertEqual(requests[2]["args"], [True, False, True, 2500.0])
        self.assertEqual(requests[3]["function"], "SetCollisionRefs")
        self.assertEqual(requests[3]["args"], [[0x123, 0x456]])
        self.assertEqual(requests[-1]["function"], "DisableAll")

    def test_manifest_limits_every_viewer_entry_to_the_dedicated_profile(self):
        manifest = tomllib.loads((debug_menu.ROOT / "tools/upgrade/manifest.toml").read_text(encoding="utf-8"))
        names = {"Debug Menu (dev only)", "Debug Menu Harness (dev only)", "MCM Helper (dev only)"}
        mods = [entry for entry in manifest["mod"] if entry["name"] in names]
        self.assertEqual({entry["name"] for entry in mods}, names)
        for entry in mods + [entry for entry in manifest["plugin"] if entry.get("mod") in names]:
            self.assertEqual(entry["profiles"], ["Dev - Debug Menu"])
        upstream = next(entry for entry in mods if entry["name"] == "Debug Menu (dev only)")
        self.assertEqual(upstream["nexus"], {"mod": 136456, "file": 790855,
                                          "sha256": "caaa10e43068ffe42438f2f72fc8ffdc272dad89b9d334598c12f517b94d916a"})


if __name__ == "__main__":
    unittest.main()
