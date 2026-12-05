"""Run with python -m unittest discover -s tools/dev -p test_lane_timings.py."""
from contextlib import ExitStack, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import lane
from test_lane_wait import DevBench, GAME, MO2

SESSION = f"MO2-{'0' * 32}"


class TimingTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.target = self.root / "MO2"
        self.timings = self.root / "launch-timings.jsonl"
        stack.enter_context(patch.object(lane, "ROOT", self.root))
        stack.enter_context(patch.object(lane, "TIMINGS", self.timings))
        stack.enter_context(patch.object(lane, "POLL", 0.02))
        stack.enter_context(patch.object(lane, "STARTUP", 5.0))
        self.stack = stack
        stack.enter_context(patch.object(lane, "process_created", side_effect=lambda pid: time.time()))
        (self.root / ".scratch" / "launch").mkdir(parents=True)
        self.script = self.root / ".scratch" / "launch" / f"{SESSION}.vbs"
        self.script.write_text("")

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.timings.read_text(encoding="utf-8").splitlines()] \
            if self.timings.is_file() else []

    def wait(self, polls: list[list[dict]], menus: list[str]) -> int:
        devbench = DevBench()
        self.stack.callback(devbench.server_close)
        self.stack.callback(devbench.shutdown)
        devbench.state["openMenus"] = menus
        config = self.target / lane.CONFIG
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({"port": devbench.server_address[1]}))

        def processes(target=None):
            rows = [] if target is None else polls.pop(0) if len(polls) > 1 else polls[0]
            return [dict(process, ExecutablePath=str(self.target / "Stock Game/SkyrimSE.exe"))
                    if process is GAME else process for process in rows]

        with patch.object(lane, "instance_processes", side_effect=processes), \
                redirect_stdout(io.StringIO()):
            return lane.wait(self.target, "menu", 2.0, self.root)

    def test_wait_records_each_phase_that_arrives_bounded_by_the_poll_before(self):
        self.assertEqual(self.wait([[], [MO2], [MO2, GAME]], ["Main Menu"]), 0)
        events = self.events()
        self.assertEqual([event["event"] for event in events], ["mo2", "game", "devbench", "menu"])
        for event in events:
            self.assertEqual(event["session"], SESSION)
            self.assertLess(event["after"], event["at"])

    def test_a_wait_right_after_the_launch_bounds_phases_already_present_by_the_launch(self):
        self.assertEqual(self.wait([[MO2, GAME]], ["Main Menu"]), 0)
        launched = round(self.script.stat().st_mtime, 2)
        self.assertEqual([(event["event"], event["after"]) for event in self.events()],
                         [(phase, launched) for phase in ("mo2", "game", "devbench", "menu")])

    def test_a_later_wait_records_only_phases_it_sees_arrive(self):
        os.utime(self.script, (time.time() - 60, time.time() - 60))
        self.assertEqual(self.wait([[MO2, GAME]], ["Main Menu"]), 0)
        self.assertEqual(self.events(), [])

    def test_sessions_fold_phases_loads_and_close_relative_to_the_launch(self):
        events = [
            {"session": "A", "instance": "MO2", "event": "launch", "at": 100.0, "mode": "mo2", "profile": "P",
             "exe": "SKSE", "enb": True, "fast_load": False, "who": "me"},
            {"session": "A", "instance": "MO2", "event": "game", "at": 106.0, "after": 105.0},
            {"session": "A", "instance": "MO2", "event": "menu", "at": 160.0, "after": 158.5},
            {"session": "A", "instance": "MO2", "event": "menu", "at": 400.0, "after": 399.0},
            {"session": "A", "instance": "MO2", "event": "load", "at": 170.0, "save": "S", "seconds": 4.5,
             "from_menu": True, "row": "r"},
            {"session": "A", "instance": "MO2", "event": "close", "at": 500.0, "seconds": 6.0},
            {"session": "B", "instance": "flat", "event": "game", "at": 1.0, "after": 0.5},
        ]
        [summary] = lane.sessions(events)
        self.assertEqual(summary["phases"], {"game": 6.0, "menu": 60.0})
        self.assertEqual(summary["poll_gap"], 1.5)
        self.assertEqual(summary["loads"], [{"save": "S", "seconds": 4.5, "from_menu": True}])
        self.assertEqual((summary["close"], summary["enb"], summary["mode"]), (6.0, True, "mo2"))


class SwitchTests(unittest.TestCase):
    """`launch --fast-load` and `--no-enb` set dev-only overrides per launch and never touch release files."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.main = self.root / "MO2"
        (self.main / "Stock Game").mkdir(parents=True)
        for name in ("ModOrganizer.ini", "ModOrganizer.exe"):
            (self.main / name).write_text("[Settings]\n", encoding="utf-8")
        for profile, mods in (("Dev - Classic", f"+{lane.WINDOW_MOD}\n+A\n"), ("1. Elder Souls", "+A\n")):
            (self.main / "profiles" / profile).mkdir(parents=True)
            (self.main / "profiles" / profile / "modlist.txt").write_text("# header\n" + mods, encoding="utf-8")
        self.custom = self.main / "mods" / lane.WINDOW_MOD / "SKSE/Plugins/SSEDisplayTweaks_custom.ini"
        self.custom.parent.mkdir(parents=True)
        stack.enter_context(patch.object(lane, "instance_processes", lambda instance=None: []))
        self.started = stack.enter_context(patch.object(lane, "run_minimized"))

    def test_fast_load_writes_the_dev_override_and_a_plain_launch_removes_it(self):
        lane.launch(self.main, "Dev - Classic", "SKSE", False, fast_load=True)
        self.assertIn("LoadingScreenFramerateLimit=120", self.custom.read_text())
        lane.launch(self.main, "Dev - Classic", "SKSE", False)
        self.assertFalse(self.custom.exists())
        self.assertEqual(self.started.call_count, 2)

    def test_fast_load_refuses_a_profile_without_the_dev_window(self):
        for profile in ("1. Elder Souls", None):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                lane.launch(self.main, profile, "SKSE", False, fast_load=True)
        self.assertFalse(self.custom.exists())
        self.started.assert_not_called()

    def test_no_enb_refuses_an_mo2_launch(self):
        with patch.object(lane, "MAIN", self.main), patch.object(lane, "refuse_under_tests"), \
                patch.object(lane, "STATUS", self.root / "status.txt"), \
                patch.object(lane, "TIMINGS", self.root / "timings.jsonl"), \
                patch.object(sys, "argv", ["lane.py", "launch", "main", "--exe", "SKSE", "--no-enb"]), \
                self.assertRaises(SystemExit) as exit:
            lane.main()
        self.assertEqual(exit.exception.code, 1)
        self.started.assert_not_called()


if __name__ == "__main__":
    unittest.main()
