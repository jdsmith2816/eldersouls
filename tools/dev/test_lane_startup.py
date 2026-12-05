"""Offline process-list regressions for SKSE/MO2 startup handoffs."""
from contextlib import ExitStack, redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import lane


class StartupTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.target = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "MO2"
        self.logs = self.target / "logs"
        self.now = 0.0
        self.rows = lambda: []
        self.created = {}
        stack.enter_context(patch.object(lane.time, "time", side_effect=lambda: 100 + self.now))
        stack.enter_context(patch.object(lane.time, "monotonic", side_effect=lambda: self.now))
        stack.enter_context(patch.object(lane.time, "sleep", side_effect=self.advance))
        stack.enter_context(patch.object(lane, "POLL", 1.0))
        stack.enter_context(patch.object(lane, "STARTUP", 5.0))
        stack.enter_context(patch.object(lane, "latest_launch", return_value=("test-session", 100.0)))
        stack.enter_context(patch.object(lane, "instance_processes", side_effect=lambda target=None: self.rows()))
        stack.enter_context(patch.object(lane, "process_created", side_effect=lambda pid: self.created.get(pid)))
        stack.enter_context(patch.object(lane, "game_folder", return_value=self.target / "Stock Game"))
        stack.enter_context(patch.object(lane, "devbench_port", return_value=8920))
        stack.enter_context(patch.object(lane, "record"))
        stack.enter_context(patch.object(lane, "log_sharers", return_value=[]))
        self.view = stack.enter_context(patch.object(lane, "devbench_view", return_value=None))
        self.output = io.StringIO()
        stack.enter_context(redirect_stdout(self.output))

    def advance(self, seconds):
        self.now += seconds

    def game(self, pid, created, path=None):
        self.created[pid] = created
        return {"Name": "SkyrimSE.exe", "ProcessId": pid,
                "ExecutablePath": str(path or self.target / "Stock Game/SkyrimSE.exe")}

    def handoff(self):
        first = self.game(8632, 100)
        real = self.game(50712, 103)
        self.rows = lambda: [first] if self.now < 1 else [] if self.now < 3 else [real]
        self.view.side_effect = lambda port: (False, {"Main Menu"}) if self.now >= 3 else None

    def test_wait_resolves_replacement_after_early_pid_exit_and_empty_snapshots(self):
        self.handoff()
        self.assertEqual(lane.wait(self.target, "menu", 10, self.logs), 0)
        self.assertEqual(self.now, 3)
        self.assertNotIn("exited:", self.output.getvalue())

    def test_launch_wait_resolves_the_same_startup_handoff(self):
        self.handoff()
        with patch.object(lane, "MAIN", self.target), patch.object(lane, "launch"), \
                patch.object(lane, "require_claim"), patch.object(lane, "refuse_under_tests"), \
                patch.object(lane, "set_status"), patch.object(lane, "enb_on", return_value=False), \
                patch.object(lane, "session_logs", return_value=self.logs), \
                patch.object(sys, "argv", ["lane.py", "launch", "main", "--exe", "SKSE", "--who", "test",
                                            "--wait", "menu", "--timeout", "10"]), \
                self.assertRaises(SystemExit) as exit:
            lane.main()
        self.assertEqual(exit.exception.code, 0)
        self.assertEqual(self.now, 3)

    def test_wait_requires_owned_path_and_postlaunch_creation_time(self):
        stale = self.game(1, 90)
        foreign = self.game(2, 101, self.target.with_name("other") / "Stock Game/SkyrimSE.exe")
        pathless = {"Name": "SkyrimSE.exe", "ProcessId": 3, "ExecutablePath": None}
        loader = {"Name": "skse64_loader.exe", "ProcessId": 4,
                  "ExecutablePath": str(self.target / "Stock Game/skse64_loader.exe")}
        real = self.game(50712, 102)
        self.rows = lambda: [stale, foreign, pathless, loader] + ([real] if self.now >= 2 else [])
        self.view.return_value = (False, {"Main Menu"})
        self.assertEqual(lane.wait(self.target, "menu", 10, self.logs), 0)
        self.assertEqual(self.now, 2)

    def test_wait_ignores_an_exited_snapshot_even_when_its_path_is_readable(self):
        exited = self.game(8632, None)
        real = self.game(50712, 102)
        self.rows = lambda: [exited] + ([real] if self.now >= 2 else [])
        self.view.return_value = (False, {"Main Menu"})
        self.assertEqual(lane.wait(self.target, "ready", 10, self.logs), 0)
        self.assertEqual(self.now, 2)

    def test_wait_uses_the_newest_live_game_when_candidates_overlap(self):
        old = self.game(8632, 100)
        real = self.game(50712, 101)
        self.rows = lambda: [old, real]
        self.assertEqual(lane.wait(self.target, "ready", 1, self.logs), 4)
        self.assertIn("PID 50712", self.output.getvalue())

    def test_wait_without_a_launch_record_accepts_an_existing_game(self):
        game = self.game(50712, 90)
        self.rows = lambda: [game]
        self.view.return_value = (False, {"Main Menu"})
        with patch.object(lane, "latest_launch", return_value=None):
            self.assertEqual(lane.wait(self.target, "menu", 10, self.logs), 0)

    def test_flat_wait_resolves_the_deployed_game_executable(self):
        game = self.game(50712, 100, self.target / "Game/SkyrimSE.exe")
        self.rows = lambda: [game]
        self.view.return_value = (False, {"Main Menu"})
        with patch.object(lane, "game_folder", return_value=self.target / "Game"):
            self.assertEqual(lane.wait(self.target, "menu", 10, self.logs), 0)

    def test_close_refuses_before_actions_when_creation_time_is_unreadable(self):
        game = self.game(50712, 100)
        self.rows = lambda: [game]
        with patch.object(lane, "process_created", side_effect=OSError("access denied")), \
                patch.object(lane, "devbench_quit") as quit_game, \
                patch.object(lane, "process_action") as action, \
                self.assertRaises(OSError):
            lane.close_instance(self.target)
        quit_game.assert_not_called()
        action.assert_not_called()

    def test_wait_reports_exit_when_startup_expires_without_a_replacement(self):
        first = self.game(8632, 100)
        self.rows = lambda: [first] if self.now < 1 else []
        self.assertEqual(lane.wait(self.target, "menu", 10, self.logs), 3)
        self.assertEqual(self.now, 5)
        self.assertIn("PID 8632", self.output.getvalue())

    def test_wait_still_reports_established_game_exit_on_the_next_poll(self):
        self.now = 10
        game = self.game(50712, 103)
        self.rows = lambda: [game] if self.now < 11 else []
        self.assertEqual(lane.wait(self.target, "menu", 10, self.logs), 3)
        self.assertEqual(self.now, 11)

    def test_close_resolves_a_late_game_before_closing_mo2(self):
        first = self.game(8632, 100)
        real = self.game(50712, 102)
        stale = self.game(50, 90)
        foreign = self.game(51, 101, self.target.with_name("other") / "Stock Game/SkyrimSE.exe")
        mo2 = {"Name": "ModOrganizer.exe", "ProcessId": 7,
               "ExecutablePath": str(self.target / "ModOrganizer.exe")}
        removed = set()
        effects = []
        self.rows = lambda: [row for row in [stale, foreign, first if self.now < 1 else real, mo2]
                             if row["ProcessId"] not in removed
                             and (row is not real or self.now >= 2)]

        def quit_game(target):
            pids = [row["ProcessId"] for row in self.rows()
                    if row["ProcessId"] in {8632, 50712}]
            effects.extend(pids)
            removed.update(pids)

        def command(args, **kwargs):
            self.assertIn("Get-Process -Id 7 ", args[-1])
            self.assertGreaterEqual(self.now, 5)
            self.assertIn(50712, removed)
            effects.append("close MO2")
            removed.add(7)
            return unittest.mock.Mock(stdout="")

        with patch.object(lane, "close_tools"), \
                patch.object(lane, "devbench_quit", side_effect=quit_game), \
                patch.object(lane.subprocess, "run", side_effect=command), \
                patch.object(lane, "post_close") as window, \
                patch.object(lane, "answer_exit_dialog") as dialog:
            lane.close_instance(self.target)
        self.assertEqual(effects, [8632, 50712, "close MO2"])
        self.assertEqual(removed, {8632, 50712, 7})
        window.assert_not_called()
        dialog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
