"""Run with python -m unittest discover -s tools/dev -p test_lane_close.py."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import ExitStack, redirect_stdout

import lane


class CloseTests(unittest.TestCase):
    def run_close(self, exit_at, unknown=False, restart=False, vanished=False):
        target = Path("main").resolve()
        other = Path("gt").resolve()
        processes = [
            {"Name": "SkyrimSE.exe", "ProcessId": 1, "ExecutablePath": str(target / "Stock Game/SkyrimSE.exe")},
            {"Name": "ModOrganizer.exe", "ProcessId": 2, "ExecutablePath": str(target / "ModOrganizer.exe")},
            {"Name": "SkyrimSE.exe", "ProcessId": 3, "ExecutablePath": str(other / "Stock Game/SkyrimSE.exe")},
        ]
        if unknown or vanished:
            processes.append({"Name": "SkyrimSE.exe", "ProcessId": 4, "ExecutablePath": None})
        events = []
        ticks = iter(range(1000))

        def snapshot(instance=None):
            return [dict(p) for p in processes if instance is None or not p["ExecutablePath"]
                    or Path(p["ExecutablePath"]).is_relative_to(instance)]

        def action(instance, name, kind):
            pids = [p["ProcessId"] for p in snapshot(instance) if p["Name"] == name and p["ExecutablePath"]]
            events.append((kind, pids))
            self.assertNotIn(3, pids)
            if name == "ModOrganizer.exe":
                self.assertNotIn(1, [p["ProcessId"] for p in processes])
                if exit_at != "dialog" and not restart:
                    processes[:] = [p for p in processes if p["ProcessId"] != 2]
                if restart:
                    processes.append({"Name": "SkyrimSE.exe", "ProcessId": 1,
                                      "ExecutablePath": str(target / "Stock Game/SkyrimSE.exe")})
            elif kind == exit_at or (exit_at == "dialog" and kind == "terminate"):
                processes[:] = [p for p in processes if p["ProcessId"] != 1]

        def devbench(instance):
            action(instance, "SkyrimSE.exe", "devbench")

        def dialog(pid):
            self.assertNotIn(1, [p["ProcessId"] for p in processes])
            events.append(("dialog", [pid]))
            processes[:] = [p for p in processes if p["ProcessId"] != pid]

        def recheck(*args, **kwargs):
            if vanished:
                processes[:] = [p for p in processes if p["ProcessId"] != 4]
            return unittest.mock.Mock(stdout="[]")

        with ExitStack() as stack:
            stack.enter_context(patch.object(lane, "require_instance"))
            stack.enter_context(patch.object(lane, "close_tools"))
            stack.enter_context(patch.object(lane, "instance_processes", side_effect=snapshot))
            stack.enter_context(patch.object(lane, "devbench_quit", side_effect=devbench))
            stack.enter_context(patch.object(lane, "process_action", side_effect=action))
            stack.enter_context(patch.object(lane, "latest_launch", return_value=None))
            stack.enter_context(patch.object(lane, "process_created", return_value=100.0))
            stack.enter_context(patch.object(lane, "answer_exit_dialog", side_effect=dialog))
            stack.enter_context(patch.object(lane.subprocess, "run", side_effect=recheck))
            stack.enter_context(patch.object(lane.time, "monotonic", side_effect=lambda: next(ticks)))
            stack.enter_context(patch.object(lane.time, "sleep"))
            stack.enter_context(redirect_stdout(io.StringIO()))
            if restart or exit_at == "never":
                with self.assertRaises(ValueError):
                    lane.launch(target, None, None, True)
            else:
                lane.launch(target, None, None, True)
        self.assertIn(3, [p["ProcessId"] for p in processes])
        return events

    def test_devbench_exits_before_mo2(self):
        self.assertEqual(self.run_close("devbench"), [("devbench", [1]), ("close", [2])])

    def test_window_close_before_mo2(self):
        self.assertEqual(self.run_close("window"), [("devbench", [1]), ("window", [1]), ("close", [2])])

    def test_termination_before_mo2(self):
        self.assertEqual(self.run_close("terminate"),
                         [("devbench", [1]), ("window", [1]), ("terminate", [1]), ("close", [2])])

    def test_failed_game_exit_leaves_mo2(self):
        self.assertEqual(self.run_close("never"), [("devbench", [1]), ("window", [1]), ("terminate", [1])])

    def test_unrelated_unreadable_paths_are_ignored(self):
        self.assertEqual(self.run_close("devbench", unknown=True), [("devbench", [1]), ("close", [2])])

    def test_vanished_pathless_process_does_not_block_close(self):
        self.assertEqual(self.run_close("devbench", vanished=True), [("devbench", [1]), ("close", [2])])

    def test_failed_liveness_query_refuses_before_actions(self):
        process = {"Name": "SkyrimSE.exe", "ProcessId": 4, "ExecutablePath": None}
        with patch.object(lane, "instance_processes", return_value=[process]), \
                patch.object(lane.subprocess, "run", side_effect=lane.subprocess.CalledProcessError(1, "query")), \
                patch.object(lane, "devbench_quit") as quit_game, self.assertRaises(lane.subprocess.CalledProcessError):
            lane.close_instance(Path("main").resolve())
        quit_game.assert_not_called()

    def test_restarted_game_prevents_dialog_answer(self):
        self.assertEqual(self.run_close("devbench", restart=True), [("devbench", [1]), ("close", [2])])

    def test_stale_dialog_answer_follows_game_exit(self):
        # The game exits at the termination stage, leaving MO2's stale waiting dialog.
        self.assertEqual(self.run_close("dialog"),
                         [("devbench", [1]), ("window", [1]), ("terminate", [1]),
                          ("close", [2]), ("dialog", [2])])

    def test_main_menu_and_blocking_hint_closed_before_quit(self):
        calls = []
        responses = iter([
            {"openMenus": ["HUD Menu", "Main Menu"]}, {},
            {"blockedBy": [{"name": "LockOnMenu"}]}, {}, {"ok": True},
        ])

        def urlopen(request, timeout):
            calls.append((request.full_url.rsplit("/", 1)[-1], json.loads(request.data)))
            response = unittest.mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(next(responses)).encode()
            return response

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            config = target / lane.CONFIG
            config.parent.mkdir(parents=True)
            config.write_text('{"port": 8999}')
            with patch.object(lane, "close_processes", return_value=[{"ProcessId": 1, "ExecutablePath": "SkyrimSE.exe"}]), \
                    patch.object(lane.subprocess, "run", return_value=unittest.mock.Mock(stdout="[1]")), \
                    patch.object(lane.urllib.request, "urlopen", side_effect=urlopen), redirect_stdout(io.StringIO()):
                lane.devbench_quit(target)
        self.assertEqual(calls, [
            ("menu", {"action": "list"}),
            ("menu", {"action": "close", "name": "Main Menu"}),
            ("console", {"action": "exec", "command": "qqq", "capture": False}),
            ("menu", {"action": "close", "name": "LockOnMenu"}),
            ("console", {"action": "exec", "command": "qqq", "capture": False}),
        ])

    def test_other_instances_listener_receives_no_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            config = target / lane.CONFIG
            config.parent.mkdir(parents=True)
            config.write_text('{"port": 8999}')
            with patch.object(lane, "close_processes", return_value=[{"ProcessId": 1, "ExecutablePath": "SkyrimSE.exe"}]), \
                    patch.object(lane.subprocess, "run", return_value=unittest.mock.Mock(stdout="[3]")), \
                    patch.object(lane.urllib.request, "urlopen") as request, redirect_stdout(io.StringIO()):
                lane.devbench_quit(target)
                request.assert_not_called()

    def test_pathless_listener_receives_no_devbench_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            config = target / lane.CONFIG
            config.parent.mkdir(parents=True)
            config.write_text('{"port": 8999}')
            with patch.object(lane, "close_processes", return_value=[
                    {"ProcessId": 1, "ExecutablePath": None}]), \
                    patch.object(lane.subprocess, "run", return_value=unittest.mock.Mock(stdout="[1]")), \
                    patch.object(lane.urllib.request, "urlopen") as request, redirect_stdout(io.StringIO()):
                lane.devbench_quit(target)
            request.assert_not_called()


class PathlessCloseTests(unittest.TestCase):
    def run_close(self, *, pathless=False, exiting=False, game_exit=True, mo2_exit=True):
        target = Path("main").resolve()
        other = target.with_name("other")
        game = {"Name": "SkyrimSE.exe", "ProcessId": 1,
                "ExecutablePath": None if pathless else str(target / "Stock Game/SkyrimSE.exe")}
        mo2 = {"Name": "ModOrganizer.exe", "ProcessId": 2,
               "ExecutablePath": str(target / "ModOrganizer.exe")}
        foreign = {"Name": "SkyrimSE.exe", "ProcessId": 3,
                   "ExecutablePath": str(other / "Stock Game/SkyrimSE.exe")}
        rows = [game, mo2, foreign]
        now = 0
        effects = []
        polls = []
        closing_mo2 = False

        def snapshot(instance=None):
            return [dict(row) for row in rows if instance is None or not row["ExecutablePath"]
                    or Path(row["ExecutablePath"]).is_relative_to(instance)]

        def quit_game(instance):
            if game in rows and (not pathless or exiting):
                effects.append("quit")
                game["ExecutablePath"] = None

        def command(args, **kwargs):
            nonlocal closing_mo2
            script = args[-1]
            if "ForEach-Object" in script:
                return unittest.mock.Mock(stdout="1" if exiting and game in rows else "[]")
            self.assertIn("Get-Process -Id 2 ", script)
            self.assertNotIn(".Kill()", script)
            self.assertIsNotNone(mo2["ExecutablePath"])
            self.assertTrue(game not in rows or pathless and not exiting)
            effects.append("close MO2")
            mo2["ExecutablePath"] = None
            closing_mo2 = True
            return unittest.mock.Mock(stdout="")

        def sleep(seconds):
            nonlocal now
            now += seconds
            polls.append(tuple(row["ProcessId"] for row in rows))
            if game_exit and game in rows and game["ExecutablePath"] is None and (not pathless or exiting):
                rows.remove(game)
            if mo2_exit and closing_mo2 and mo2 in rows:
                rows.remove(mo2)

        with patch.object(lane, "instance_processes", side_effect=snapshot), \
                patch.object(lane, "close_tools"), \
                patch.object(lane, "devbench_quit", side_effect=quit_game), \
                patch.object(lane.subprocess, "run", side_effect=command), \
                patch.object(lane, "latest_launch", return_value=None), \
                patch.object(lane, "process_created", return_value=100.0), \
                patch.object(lane, "post_close") as window, \
                patch.object(lane, "answer_exit_dialog") as dialog, \
                patch.object(lane.time, "sleep", side_effect=sleep), \
                patch.object(lane.time, "monotonic", side_effect=lambda: now), \
                redirect_stdout(io.StringIO()):
            if not game_exit or not mo2_exit:
                with self.assertRaises(ValueError):
                    lane.close_instance(target)
            else:
                lane.close_instance(target)
        window.assert_not_called()
        dialog.assert_not_called()
        self.assertIn(foreign, rows)
        return effects, rows, polls, now

    def test_recorded_game_and_mo2_path_loss_waits_for_exit(self):
        effects, rows, polls, _ = self.run_close()
        self.assertEqual(effects, ["quit", "close MO2"])
        self.assertEqual([row["ProcessId"] for row in rows], [3])
        self.assertEqual(polls, [(1, 2, 3), (2, 3)])

    def test_unopenable_pathless_game_waits_without_termination(self):
        effects, rows, polls, _ = self.run_close(pathless=True, exiting=True)
        self.assertEqual(effects, ["quit", "close MO2"])
        self.assertEqual([row["ProcessId"] for row in rows], [3])
        self.assertIn((1, 2, 3), polls)

    def test_unrelated_pathless_game_does_not_block_mo2(self):
        effects, rows, _, _ = self.run_close(pathless=True)
        self.assertEqual(effects, ["close MO2"])
        self.assertEqual([row["ProcessId"] for row in rows], [1, 3])

    def test_recorded_pathless_game_timeout_leaves_mo2_running(self):
        effects, rows, _, elapsed = self.run_close(game_exit=False)
        self.assertEqual(effects, ["quit"])
        self.assertEqual([row["ProcessId"] for row in rows], [1, 2, 3])
        self.assertEqual(elapsed, 15)

    def test_unopenable_pathless_game_timeout_leaves_mo2_running(self):
        effects, rows, _, elapsed = self.run_close(pathless=True, exiting=True, game_exit=False)
        self.assertEqual(effects, ["quit"])
        self.assertEqual([row["ProcessId"] for row in rows], [1, 2, 3])
        self.assertEqual(elapsed, 15)

    def test_recorded_pathless_mo2_timeout_does_not_answer_dialog(self):
        effects, rows, _, elapsed = self.run_close(mo2_exit=False)
        self.assertEqual(effects, ["quit", "close MO2"])
        self.assertEqual([row["ProcessId"] for row in rows], [2, 3])
        self.assertEqual(elapsed, 15.25)


class LaunchTests(unittest.TestCase):
    def test_running_processes_in_any_instance_block_launch_and_report_paths(self):
        for name in ("ModOrganizer.exe", "SkyrimSE.exe"):
            for relative in ("main", "another-instance"):
                with self.subTest(name=name, instance=relative), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    target = root / "main"
                    target.mkdir()
                    (target / "ModOrganizer.exe").touch()
                    ini = target / "ModOrganizer.ini"
                    ini.write_text("[General]\nselected_profile=Dev\n")
                    path = str(root / relative / name)
                    process = {"Name": name, "ProcessId": 123, "ExecutablePath": path}
                    with patch.object(lane, "instance_processes", return_value=[process]), \
                         patch.object(lane.subprocess, "Popen") as spawn:
                        with self.assertRaises(ValueError) as error:
                            lane.launch(target, None, None, False)
                    self.assertIn(path, str(error.exception))
                    self.assertEqual(ini.read_text(), "[General]\nselected_profile=Dev\n")
                    spawn.assert_not_called()

    def test_unreadable_process_path_blocks_launch(self):
        with patch.object(lane, "require_instance"), \
             patch.object(lane, "instance_processes", return_value=[
                 {"Name": "ModOrganizer.exe", "ProcessId": 123, "ExecutablePath": None}
             ]), patch.object(lane.subprocess, "Popen") as spawn:
            with self.assertRaises(ValueError):
                lane.launch(Path("main"), None, None, False)
            spawn.assert_not_called()

    def test_no_running_process_allows_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / "ModOrganizer.exe").touch()
            (target / "ModOrganizer.ini").write_text("[General]\nselected_profile=Dev\n")
            with patch.object(lane, "ROOT", target), \
                 patch.object(lane, "instance_processes", return_value=[]), \
                 patch.object(lane.subprocess, "Popen") as spawn, redirect_stdout(io.StringIO()):
                lane.launch(target, None, None, False)
            spawn.assert_called_once()
            script = next((target / ".scratch" / "launch").glob("*.vbs"))
            self.assertIn(str(target / "ModOrganizer.exe"), script.read_text(encoding="utf-16"))
            self.assertIn("use_splash=false", (target / "ModOrganizer.ini").read_text())


if __name__ == "__main__":
    unittest.main()
