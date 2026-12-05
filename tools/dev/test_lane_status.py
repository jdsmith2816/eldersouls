"""Run with python -m unittest discover -s tools/dev -p test_lane_status.py."""
import os
import subprocess
from contextlib import ExitStack
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

import lane

LINE = re.compile(r"[0-9]{2}:[0-9]{2} \[(?P<instance>[^\]]+)\] (?P<entry>.*)")


class StatusTests(unittest.TestCase):
    """`lane.py launch` and `--close` keep .scratch\\ingame-status.txt in step with the running games."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.status = root / ".scratch" / "ingame-status.txt"
        (root / "lanes" / "flat").mkdir(parents=True)
        (root / "lanes" / "flat" / "lane.toml").write_text('kind = "flat"\nprofile = "Dev - Classic"\n', encoding="utf-8")
        stack.enter_context(patch.object(lane, "STATUS", self.status))
        stack.enter_context(patch.object(lane, "TIMINGS", root / "launch-timings.jsonl"))
        stack.enter_context(patch.object(lane, "QUEUE", root / ".scratch" / "game-queue.json"))
        stack.enter_context(patch.object(lane, "MAIN", root / "MO2"))
        stack.enter_context(patch.object(lane, "LANES", root / "lanes"))
        self.launch = stack.enter_context(patch.object(lane, "launch"))
        self.launch_flat = stack.enter_context(patch.object(lane, "launch_flat"))
        stack.enter_context(patch.object(lane, "refuse_under_tests"))
        stack.enter_context(patch.object(lane, "require_claim"))

    def run_lane(self, *arguments):
        with patch.object(sys, "argv", ["lane.py", *arguments]):
            try:
                lane.main()
            except SystemExit as exit:
                return exit.code
        return 0

    def entries(self):
        lines = self.status.read_text(encoding="utf-8").splitlines()
        if lines == ["idle: no agent in game"]:
            return {}
        matches = [LINE.fullmatch(line) for line in lines]
        self.assertTrue(all(matches), lines)
        return {match["instance"]: match["entry"] for match in matches}

    def test_launch_names_the_agent_and_its_work(self):
        self.status.parent.mkdir()
        self.status.write_text("idle: no agent in game\n", encoding="utf-8")
        self.run_lane("launch", "main", "--profile", "Dev - Classic", "--exe", "SKSE",
                      "--who", "GapTests", "--doing", "concurrency test")
        self.assertEqual(self.entries(), {"MO2": "GapTests: concurrency test"})

    def test_launch_without_doing_describes_the_launch(self):
        self.run_lane("launch", "main", "--profile", "Dev - Classic", "--exe", "SKSE", "--who", "Runner")
        self.assertEqual(self.entries(), {"MO2": "Runner: Dev - Classic, SKSE"})
        self.run_lane("launch", "flat", "--flat", "--who", "Runner")
        self.assertEqual(self.entries()["flat"], "Runner: flat lane, profile Dev - Classic")

    def test_launch_without_who_refuses_before_starting(self):
        self.assertEqual(self.run_lane("launch", "main", "--exe", "SKSE"), 1)
        self.launch.assert_not_called()
        self.assertFalse(self.status.exists())

    def test_two_games_each_keep_a_line_until_the_last_closes(self):
        self.run_lane("launch", "main", "--exe", "SKSE", "--who", "A", "--doing", "rows")
        self.run_lane("launch", "flat", "--flat", "--who", "B", "--doing", "probe")
        self.assertEqual(self.entries(), {"MO2": "A: rows", "flat": "B: probe"})
        self.run_lane("launch", "flat", "--flat", "--close")
        self.assertEqual(self.entries(), {"MO2": "A: rows"})
        self.run_lane("launch", "main", "--close")
        self.assertEqual(self.status.read_text(encoding="utf-8"), "idle: no agent in game\n")

    def test_relaunch_replaces_the_instance_line_and_drops_stale_narration(self):
        self.run_lane("launch", "main", "--exe", "SKSE", "--who", "A", "--doing", "rows")
        with self.status.open("a", encoding="utf-8") as status:
            status.write("12:00 DeathFixtures: loading the respawn fixture\n")
        self.run_lane("launch", "main", "--exe", "SKSE", "--who", "B", "--doing", "more rows")
        self.assertEqual(self.entries(), {"MO2": "B: more rows"})

    def test_a_failed_launch_or_close_leaves_the_status_alone(self):
        self.run_lane("launch", "main", "--exe", "SKSE", "--who", "A", "--doing", "rows")
        before = self.status.read_text(encoding="utf-8")
        self.launch.side_effect = ValueError("Skyrim did not exit; leaving MO2 running.")
        self.assertEqual(self.run_lane("launch", "main", "--close"), 1)
        self.launch_flat.side_effect = ValueError("A SkyrimSE.exe outside MO2 uses Documents")
        self.assertEqual(self.run_lane("launch", "flat", "--flat", "--who", "B"), 1)
        self.assertEqual(self.status.read_text(encoding="utf-8"), before)

    def test_close_refuses_status_arguments(self):
        self.assertEqual(self.run_lane("launch", "main", "--close", "--doing", "rows"), 1)
        self.launch.assert_not_called()


class LaunchGuardTests(unittest.TestCase):
    """`lane.py launch` starts MO2 beside a flat-lane game, but never beside MO2 or an MO2-run Skyrim."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.main = self.root / "MO2"
        self.main.mkdir()
        for name in ("ModOrganizer.ini", "ModOrganizer.exe"):
            (self.main / name).write_text("[Settings]\n", encoding="utf-8")
        for name, kind in (("flat", "flat"), ("copy", "mo2")):
            (self.root / "lanes" / name / "Game").mkdir(parents=True)
            (self.root / "lanes" / name / "lane.toml").write_text(f'kind = "{kind}"\n', encoding="utf-8")
        self.processes = []
        stack.enter_context(patch.object(lane, "instance_processes", lambda instance=None: self.processes))
        self.started = stack.enter_context(patch.object(lane, "run_minimized"))

    def process(self, name, path):
        self.processes.append({"Name": name, "ProcessId": len(self.processes) + 1,
                               "ExecutablePath": str(path) if path else None})

    def test_launches_beside_a_flat_lane_game(self):
        self.process("SkyrimSE.exe", self.root / "lanes" / "flat" / "Game" / "SkyrimSE.exe")
        lane.launch(self.main, None, "SKSE", False)
        self.started.assert_called_once()

    def test_refuses_beside_mo2_or_any_other_skyrim(self):
        for name, path in (("ModOrganizer.exe", self.main / "ModOrganizer.exe"),
                           ("SkyrimSE.exe", self.main / "Stock Game" / "SkyrimSE.exe"),
                           ("SkyrimSE.exe", self.root / "lanes" / "copy" / "Game" / "SkyrimSE.exe"),
                           ("SkyrimSE.exe", None)):
            with self.subTest(name=name, path=path):
                self.processes[:] = []
                self.process("SkyrimSE.exe", self.root / "lanes" / "flat" / "Game" / "SkyrimSE.exe")
                self.process(name, path)
                with self.assertRaises(ValueError):
                    lane.launch(self.main, None, "SKSE", False)
                self.started.assert_not_called()


class TestRunGuardTests(unittest.TestCase):
    def test_launch_refuses_under_es_testing(self):
        result = subprocess.run([sys.executable, str(Path(lane.__file__)), "launch", "main", "--close"],
                                capture_output=True, text=True, env={**os.environ, "ES_TESTING": "1"}, timeout=60)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ES_TESTING=1", result.stderr)


if __name__ == "__main__":
    unittest.main()
