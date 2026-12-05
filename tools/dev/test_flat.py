"""Run with python -m unittest discover -s tools/dev -p test_flat.py."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

import flat

PORT = 8999
WIDE = "[Render]\nBorderlessUpscale=true\nResolution=1680x720\nResolutionScale=1.00\n[Window]\nLockCursor=true\n"


class DeployTests(unittest.TestCase):
    """A fake portable MO2 instance whose profile has conflicts, deployed into a lane on the same volume."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.instance = root / "MO2"
        self.lane = root / "lane"
        files = {
            "ModOrganizer.ini": "[General]\ngamePath=@ByteArray(Stock Game)\n",
            "Stock Game/SkyrimSE.exe": "exe",
            "Stock Game/ScreenShot1.png": "screenshot",
            "Stock Game/enbcache/data.enbc": "cache",
            "Stock Game/Data/Update.esm": "vanilla",
            "Stock Game/Data/Skyrim.esm": "vanilla",
            "mods/Low/Update.esm": "low",
            "mods/Low/Interface/hudmenu.swf": "low",
            "mods/High/interface/HUDMENU.SWF": "high",
            "mods/High/SKSE/Plugins/devbench/config.json": json.dumps({"port": 8921, "enabled": True}),
            "mods/High/SKSE/Plugins/SSEDisplayTweaks.ini": WIDE,
            "mods/Disabled/Skyrim.esm": "disabled",
            "mods/Group_separator/meta.ini": "",
            "overwrite/SKSE/Plugins/Writer.ini": "written",
        }
        for rel, text in files.items():
            (self.instance / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.instance / rel).write_text(text)
        profile = self.instance / "profiles" / "P"
        profile.mkdir(parents=True)
        (profile / "modlist.txt").write_text("# header\n+High\n-Disabled\n+Group_separator\n+Low\n*DLC: Dawnguard\n")
        for name in flat.OWNED:
            (profile / name).write_text("[General]\nsLocalSavePath=__MO_Saves\\\n" if name.endswith(".ini") else name)
        (profile / "SkyrimPrefs.ini").write_text("[Display]\niSize H =720\niSize W =1680\n")

    def deploy(self, resolution: str = flat.DEV_RESOLUTION) -> dict:
        return flat.deploy(self.lane, self.instance, "P", PORT, resolution)

    def check(self, resolution: str = flat.DEV_RESOLUTION) -> list[str]:
        with redirect_stdout(io.StringIO()):
            return flat.check(self.lane, self.instance, "P", PORT, resolution, {"Data/Interface/hudmenu.swf": "High"})

    def game(self, rel: str) -> Path:
        return self.lane / flat.GAME / rel

    def same_file(self, a: Path, b: Path) -> bool:
        return os.path.samefile(a, b)

    def test_highest_priority_wins_and_is_hardlinked(self):
        self.deploy()
        self.assertTrue(self.same_file(self.game("Data/Interface/hudmenu.swf"), self.instance / "mods/High/interface/HUDMENU.SWF"))
        self.assertTrue(self.same_file(self.game("Data/Update.esm"), self.instance / "mods/Low/Update.esm"))
        self.assertTrue(self.same_file(self.game("Data/Skyrim.esm"), self.instance / "Stock Game/Data/Skyrim.esm"))
        self.assertTrue(self.same_file(self.game("SkyrimSE.exe"), self.instance / "Stock Game/SkyrimSE.exe"))
        self.assertFalse(self.game("ScreenShot1.png").exists())

    def test_rewritable_files_are_copies_and_devbench_gets_the_lane_port(self):
        self.deploy()
        for rel, source in (("Data/SKSE/Plugins/Writer.ini", "overwrite/SKSE/Plugins/Writer.ini"),
                            ("enbcache/data.enbc", "Stock Game/enbcache/data.enbc")):
            self.assertFalse(self.same_file(self.game(rel), self.instance / source))
            self.assertEqual(self.game(rel).read_bytes(), (self.instance / source).read_bytes())
        config = json.loads(self.game("Data/SKSE/Plugins/devbench/config.json").read_text())
        self.assertEqual(config, {"port": PORT, "enabled": True})

    def test_profile_redirects_saves_and_keeps_plugin_lists(self):
        self.deploy()
        self.assertEqual((self.lane / "Profile/Skyrim.ini").read_text(), "[General]\nsLocalSavePath=ESFlat-lane\\\n")
        self.assertEqual((self.lane / "Profile/plugins.txt").read_text(), "plugins.txt")
        self.assertEqual((self.lane / "Profile/modlist.txt").read_bytes(),
                         (self.instance / "profiles/P/modlist.txt").read_bytes())
        self.assertFalse(os.path.samefile(self.lane / "Profile/modlist.txt",
                                         self.instance / "profiles/P/modlist.txt"))

    def test_refresh_is_idempotent_and_repairs_drift(self):
        self.deploy()
        self.assertEqual(self.deploy()["unchanged"], 8)
        self.game("Data/Update.esm").unlink()
        self.game("Data/Update.esm").write_text("drift")
        self.game("Data/new.txt").write_text("game output")
        counts = self.deploy()
        self.assertEqual((counts["linked"], counts["moved aside"]), (1, 1))
        self.assertTrue(self.same_file(self.game("Data/Update.esm"), self.instance / "mods/Low/Update.esm"))
        self.assertEqual([path.read_text() for path in (self.lane / "written").rglob("new.txt")], ["game output"])

    def test_check_passes_on_a_deploy_and_fails_on_drift(self):
        self.deploy()
        self.assertEqual(self.check(), [])
        self.game("Data/Interface/hudmenu.swf").unlink()
        self.game("Data/Interface/hudmenu.swf").write_text("stale")
        self.assertIn("not High's file: data/interface/hudmenu.swf", self.check())

    def test_check_skips_devbench_runtime_output_from_either_game(self):
        outputs = ("runtime.json", "mcp-bridge.json")
        for name in outputs:
            source = self.instance / "overwrite/SKSE/Plugins/devbench" / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(json.dumps({"port": 8921}))
        self.deploy()
        for name in outputs:
            source = self.instance / "overwrite/SKSE/Plugins/devbench" / name
            target = self.game("Data/SKSE/Plugins/devbench") / name
            source.write_text(json.dumps({"port": 8922}))
            target.write_text(json.dumps({"port": PORT}))
        self.assertEqual(self.check(), [])
        for name in outputs:
            (self.game("Data/SKSE/Plugins/devbench") / name).unlink()
        self.assertEqual(self.check(), [])
        for name in outputs:
            (self.instance / "overwrite/SKSE/Plugins/devbench" / name).unlink()
            (self.game("Data/SKSE/Plugins/devbench") / name).write_text(json.dumps({"port": PORT}))
        self.assertEqual(self.check(), [])

    def test_check_rejects_the_wrong_devbench_config_port(self):
        self.deploy()
        self.game("Data/SKSE/Plugins/devbench/config.json").write_text(json.dumps({"port": 8921, "enabled": True}))
        self.assertEqual(self.check(), ["not High's file: data/skse/plugins/devbench/config.json"])

    def test_check_skips_logs_and_caches_either_game_rewrites(self):
        log = self.instance / "mods/High/SKSE/Plugins/ActorLimitFix.log"
        log.write_text("deploy-time log")
        self.deploy()
        log.write_text("MO2's game rewrote its log")
        (self.instance / "mods/Low/SKSE/Plugins/bugfixessse.log").parent.mkdir(parents=True)
        (self.instance / "mods/Low/SKSE/Plugins/bugfixessse.log").write_text("created after the deploy")
        (self.instance / "Stock Game/enbcache/data.enbc").write_text("rebuilt cache")
        self.game("Data/SKSE/Plugins/flat-game.log").write_text("the flat game's own log")
        self.assertEqual(self.check(), [])
        (self.instance / "overwrite/SKSE/Plugins/Writer.ini").write_text("rewritten config")
        self.assertIn("not overwrite's file: data/skse/plugins/writer.ini", self.check())

    def test_lane_gets_the_dev_window_whatever_size_mo2_was_left_at(self):
        self.deploy()
        tweaks = self.game("Data/SKSE/Plugins/SSEDisplayTweaks.ini").read_text()
        self.assertEqual(tweaks, "[Render]\nBorderlessUpscale=false\nResolution=1280x720\nResolutionScale=1.00\n"
                                 "[Window]\nLockCursor=false\n")
        self.assertEqual((self.lane / "Profile/SkyrimPrefs.ini").read_text(), "[Display]\niSize H=720\niSize W=1280\n")
        self.assertEqual((self.instance / "mods/High/SKSE/Plugins/SSEDisplayTweaks.ini").read_text(), WIDE)

    def test_resolution_override_and_check_assert_the_window(self):
        self.deploy("1920x540")
        self.assertIn("Resolution=1920x540", self.game("Data/SKSE/Plugins/SSEDisplayTweaks.ini").read_text())
        self.assertEqual(self.check("1920x540"), [])
        self.assertIn("window: Profile/SkyrimPrefs.ini iSize is 1920x540, not 1280x720", self.check())
        self.deploy()
        self.assertEqual(self.check(), [])

    def test_launch_switches_park_enb_and_keep_its_frame_limit(self):
        enb = self.instance / "Stock Game/d3d11.dll"
        enb.write_text("enb")
        (self.instance / "Stock Game/enblocal.ini").write_text("[LIMITER]\nEnableFPSLimit=true\nFPSLimit=59.0\n")
        self.deploy()
        custom = self.game("Data/SKSE/Plugins/SSEDisplayTweaks_custom.ini")
        flat.set_switches(self.lane, enb=False, fast_load=True)
        self.assertFalse(self.game("d3d11.dll").exists())
        self.assertEqual(custom.read_text(), "[Render]\nFramerateLimit=59.0\nLoadingScreenFramerateLimit=120\n"
                                             "LoadingScreenFramerateLimitVSyncOff=true\n")
        self.assertEqual(self.check(), [])
        self.assertEqual(self.deploy()["moved aside"], 0)
        flat.set_switches(self.lane, enb=True, fast_load=False)
        self.assertTrue(self.same_file(self.game("d3d11.dll"), enb))
        self.assertFalse(custom.exists())
        self.assertEqual(self.check(), [])


if __name__ == "__main__":
    unittest.main()
