"""Run with python -m unittest discover -s tools/dev -p test_lane_wait.py."""
from contextlib import ExitStack, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import lane

MO2 = {"Name": "ModOrganizer.exe", "ProcessId": 1}
GAME = {"Name": "SkyrimSE.exe", "ProcessId": 2}


class DevBench(ThreadingHTTPServer):
    """Answers the inspect and menu calls `lane.py wait` makes, from mutable state."""

    def __init__(self):
        self.state = {"playerLoaded": False, "openMenus": []}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                handler.rfile.read(int(handler.headers["Content-Length"]))
                tool = handler.path.rsplit("/", 1)[-1]
                body = {"playerLoaded": self.state["playerLoaded"]} if tool == "inspect" \
                    else {"openMenus": [{"name": name} for name in self.state["openMenus"]]}
                data = json.dumps(body).encode()
                handler.send_response(200)
                handler.send_header("Content-Length", str(len(data)))
                handler.end_headers()
                handler.wfile.write(data)

            def log_message(handler, *args):
                pass

        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class WaitTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.target = root / "MO2"
        self.crashes = root / "SKSE"
        self.crashes.mkdir()
        self.launches = root / ".scratch" / "launch"
        self.launches.mkdir(parents=True)
        self.devbench = DevBench()
        stack.callback(self.devbench.server_close)
        stack.callback(self.devbench.shutdown)
        self.use_port(self.devbench.server_address[1])
        self.processes = [[MO2, GAME]]
        stack.enter_context(patch.object(lane, "ROOT", root))
        stack.enter_context(patch.object(lane, "TIMINGS", root / "launch-timings.jsonl"))
        stack.enter_context(patch.object(lane, "QUEUE", root / ".scratch" / "game-queue.json"))
        stack.enter_context(patch.object(lane, "POLL", 0.02))
        stack.enter_context(patch.object(lane, "STARTUP", 0.3))
        stack.enter_context(patch.object(lane, "instance_processes", self.process_list))
        stack.enter_context(patch.object(lane, "process_created", side_effect=lambda pid: time.time()))

    def use_port(self, port):
        config = self.target / lane.CONFIG
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({"port": port}))

    def process_list(self, target=None):
        if target is None:
            return []  # no other game runs
        self.assertEqual(target, self.target)
        rows = self.processes.pop(0) if len(self.processes) > 1 else self.processes[0]
        return [dict(process, ExecutablePath=str(self.target / "Stock Game/SkyrimSE.exe"))
                if process is GAME else process for process in rows]

    def file(self, folder, name, age):
        path = folder / name
        path.write_text("")
        moment = time.time() - age
        os.utime(path, (moment, moment))
        return path

    def wait(self, goal, timeout=1.0):
        out = io.StringIO()
        with redirect_stdout(out):
            started = time.monotonic()
            code = lane.wait(self.target, goal, timeout, self.crashes.parent)
        return code, out.getvalue(), time.monotonic() - started

    def test_main_menu_is_reached(self):
        self.processes = [[MO2], [MO2, GAME]]
        self.devbench.state["openMenus"] = ["Cursor Menu", "Main Menu"]
        code, out, _ = self.wait("menu")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("menu: reached"))

    def test_loaded_waits_for_the_loading_menu_to_close(self):
        self.devbench.state.update(playerLoaded=True, openMenus=["Loading Menu"])
        threading.Timer(0.2, lambda: self.devbench.state.update(openMenus=["HUD Menu"])).start()
        code, out, elapsed = self.wait("loaded")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(elapsed, 0.2)

    def test_crash_reports_the_newest_log_written_since_the_launch(self):
        self.file(self.launches, f"MO2-{'0' * 32}.vbs", 60)
        self.file(self.launches, f"MO2-{'1' * 32}.vbs", 30)
        self.file(self.crashes, "crash-before.log", 45)
        self.file(self.crashes, "crash-older.log", 20)
        newest = self.file(self.crashes, "crash-newest.log", 10)
        self.processes = [[MO2, GAME], [MO2, GAME], [MO2]]
        code, out, elapsed = self.wait("loaded", timeout=30)
        self.assertEqual(code, 3)
        self.assertEqual(out, f"crashed: SkyrimSE.exe (PID 2) exited after 0s; crash log: {newest}\n")
        self.assertLess(elapsed, 2)

    def test_exit_without_a_new_crash_log_reports_exited(self):
        self.file(self.launches, f"MO2-{'0' * 32}.vbs", 30)
        self.file(self.crashes, "crash-before.log", 45)
        self.processes = [[MO2, GAME], []]
        code, out, elapsed = self.wait("menu", timeout=30)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("exited: SkyrimSE.exe (PID 2) exited"))
        self.assertLess(elapsed, 2)

    def test_crash_before_the_wait_started_is_reported_at_once(self):
        self.file(self.launches, f"MO2-{'0' * 32}.vbs", 30)
        crash = self.file(self.crashes, "crash-new.log", 10)
        self.processes = [[MO2]]
        code, out, elapsed = self.wait("menu", timeout=30)
        self.assertEqual(code, 3)
        self.assertEqual(out, f"crashed: SkyrimSE.exe is not running; crash log: {crash}\n")
        self.assertLess(elapsed, 2)

    def test_nothing_started_reports_exited_after_the_startup_grace(self):
        self.processes = [[]]
        code, out, _ = self.wait("menu", timeout=30)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("exited: no ModOrganizer.exe or SkyrimSE.exe started"))

    def test_state_not_reached_while_devbench_answers_is_a_timeout(self):
        self.devbench.state["openMenus"] = ["Main Menu"]
        code, out, _ = self.wait("loaded", timeout=0.2)
        self.assertEqual(code, 2)
        self.assertIn("open menus: Main Menu", out)

    def test_game_not_started_by_the_timeout_is_a_timeout(self):
        self.processes = [[MO2]]
        code, _, _ = self.wait("menu", timeout=0.2)
        self.assertEqual(code, 2)

    def test_live_game_with_silent_devbench_is_unresponsive(self):
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            port = closed.getsockname()[1]
        self.use_port(port)
        code, out, _ = self.wait("ready", timeout=0.2)
        self.assertEqual(code, 4)
        self.assertTrue(out.startswith("unresponsive: SkyrimSE.exe (PID 2) is alive"))

    def test_launch_wait_reads_crash_logs_from_the_dev_profile(self):
        (self.target / "plugins").mkdir()
        (self.target / "plugins" / "es_profile_logs.py").write_text("")
        (self.target / "ModOrganizer.ini").write_text("[General]\nselected_profile=@ByteArray(Dev - Classic)\n")
        crashes = self.target / "profiles" / "Dev - Classic" / "logs" / "SKSE"
        crashes.mkdir(parents=True)
        crash = self.file(crashes, "crash-new.log", -5)
        self.processes = [[MO2, GAME], []]
        out = io.StringIO()
        with patch.object(lane, "MAIN", self.target), patch.object(lane, "launch") as launch, \
             patch.object(lane, "refuse_under_tests"), patch.object(lane, "STATUS", self.target / "ingame-status.txt"), \
             patch.object(lane, "require_claim"), \
             patch.object(sys, "argv", ["lane.py", "launch", "main", "--exe", "SKSE", "--who", "WaitTests", "--wait"]), \
             redirect_stdout(out), self.assertRaises(SystemExit) as exit:
            lane.main()
        launch.assert_called_once_with(self.target, None, "SKSE", False, False)
        self.assertEqual(exit.exception.code, 3)
        self.assertIn(f"crash log: {crash}", out.getvalue())


class ViewTests(unittest.TestCase):
    def test_unknown_player_state_is_not_a_confirmed_unloaded_player(self):
        for body in (b'{}', b'{"playerLoaded": null}', b'{"playerLoaded": "false"}', b'{"error": "busy"}'):
            with self.subTest(body=body), patch.object(lane.urllib.request, "urlopen", return_value=io.BytesIO(body)):
                self.assertIsNone(lane.devbench_view(1))

    def test_unanswered_probe_is_unknown_and_has_a_short_timeout(self):
        with patch.object(lane.urllib.request, "urlopen", side_effect=TimeoutError) as request:
            self.assertIsNone(lane.devbench_view(1))
            self.assertLessEqual(request.call_args.kwargs["timeout"], 1)


if __name__ == "__main__":
    unittest.main()
