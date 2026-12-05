"""Offline orchestration tests. These do not certify a Skyrim test row."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import make_fixtures
import runtime_evidence
import runtime_tests
from runtime_evidence import LogCursor
from runtime_tests import ROWS, GameLost, Row, RowTimeout, batch_items, quit_transition_vm_race, reference

PID = 4242
GAME_EXE = str(Path(__file__).resolve().parents[3] / "MO2/Stock Game/SkyrimSE.exe")
REFERENCES = {"GetCheckpointReference", "GetGraveReference", "GetCheckpointSource", "GetFormFromFile"}

class QuitVmRaceTests(unittest.TestCase):
    def test_the_quit_site_within_a_few_seconds_is_the_known_race(self):
        text = "Unhandled exception at 0x7FF7C3C1EF1A SkyrimSE.exe+144EF1A\n"
        self.assertTrue(quit_transition_vm_race(text, 2.5))
        self.assertFalse(quit_transition_vm_race(text, 30))
        self.assertFalse(quit_transition_vm_race(text, -0.1))
        self.assertFalse(quit_transition_vm_race("Unhandled exception\n", 1))


class FakeGame:
    """A local DevBench REST stand-in: a game that loads a save, then keeps answering, hangs, or exits."""

    def __init__(self, papyrus_log, native_log, crash_dir, after_load="answer"):
        self.papyrus_log, self.native_log, self.crash_dir = papyrus_log, native_log, crash_dir
        self.after_load, self.state = after_load, "answer"
        self.at_main_menu = False
        self.calls = []
        game = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, tool, args):
                game.calls.append((tool, args))
                if game.state == "exited":
                    self.close_connection = True
                    return
                status, body = game.respond(tool, args)
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.reply("health", {})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                self.reply(self.path.rsplit("/", 1)[1], json.loads(body))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def processes(self, instance=None):
        return [] if self.state == "exited" else [{"Name": "SkyrimSE.exe", "ProcessId": PID, "ExecutablePath": GAME_EXE}]

    def load_save(self):
        with self.papyrus_log.open("a", encoding="utf-8") as log:
            log.write("[12/04/2026 - 02:10:11AM] error: Cannot call GetValue() on a None object\n"
                      "stack:\n"
                      "\t[ElderSouls_Death_MainQuest (0E0DC56B)].ElderSouls_DeathScript.OnUpdate() - Line 12\n"
                      "[12/04/2026 - 02:10:12AM] VM is freezing...\n"
                      "[12/04/2026 - 02:10:13AM] ElderSouls: respawn phase 0\n")
        with self.native_log.open("a", encoding="utf-8") as log:
            log.write("[info] death protection idle\n")
        if self.after_load == "exited":
            (self.crash_dir / "crash-2026-12-04-02-10-14.log").write_text("Unhandled exception\n", encoding="utf-8")
        self.at_main_menu = False
        self.state = self.after_load

    def respond(self, tool, args):
        if tool == "health":
            return 200, {"ok": True, "frame": 900, "lastTaskFrame": 640, "pendingTasks": 3, "pid": PID}
        if self.state == "hung":
            return 504, {"error": "main-thread task timed out", "code": 504}
        if tool == "inspect":
            return 200, {"state": {"playerLoaded": True, "frame": 900, "pid": PID},
                         "scene": {"cell": {"formId": "0x0000961B"}, "position": [1.0, 2.0, 3.0]},
                         "player": {"race": {"editorId": "NordRace"}, "actorValues": {"health": {"current": 90, "max": 100}}},
                         }.get(args["kind"], {})
        if tool == "menu":
            return 200, {"openMenus": ["Main Menu"] if self.at_main_menu else ["HUD Menu"], "messageBoxOpen": False}
        if tool == "game" and args.get("action") == "getTimeScale":
            return 200, {"effective": 1.0, "requested": 1.0, "leased": False}
        if tool == "game":
            self.load_save()
            return 200, {"loaded": True}
        if tool == "capture":
            path = Path(args["outDir"]) / (args["checkpointId"] + ".png")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"\x89PNG")
            return 200, {"path": str(path)}
        if tool == "console":
            return 200, {"output": ["::RespawnPhase_var = 0"]}
        if tool == "papyrus":
            function = args["function"]
            if function == "QuitToMainMenu":
                self.at_main_menu = True
            if function in REFERENCES:
                value = {"formId": "0x00001234"}
            elif function == "IsInitialized":
                value = True
            elif function == "GetValue":
                value = 1.0 if args.get("self") == {"form": "KillMove"} else 0.0
            elif function.startswith("GetPosition"):
                value = 0.0
            elif function.startswith(("Is", "Was")):
                value = False
            else:
                value = 0
            return 200, {"called": True, "returned": value, "returnedType": type(value).__name__}
        return 200, {}


class OfflineGame(unittest.TestCase):
    """A temporary game-documents folder and a fake DevBench, patched into both runner modules."""

    after_load = "answer"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.papyrus_log, self.native_log = self.root / "Papyrus.0.log", self.root / "ElderSoulsDeath.log"
        self.crash_dir = self.root / "SKSE"
        self.crash_dir.mkdir()
        old_crash = self.crash_dir / "crash-2026-12-01-00-00-00.log"
        old_crash.write_text("an earlier session\n", encoding="utf-8")
        os.utime(old_crash, (time.time() - 3600, time.time() - 3600))
        self.papyrus_log.write_text("[12/04/2026 - 01:00:00AM] error: from before the row\n", encoding="utf-8")
        self.game = FakeGame(self.papyrus_log, self.native_log, self.crash_dir, self.after_load)
        self.addCleanup(self.game.close)
        for name, value in (("PAPYRUS_LOG", self.papyrus_log), ("NATIVE_LOG", self.native_log), ("CRASH_LOGS", self.crash_dir)):
            self.enterContext(patch.object(runtime_evidence, name, value))
        self.enterContext(patch("runtime_tests.instance_processes", self.game.processes))
        for name, value in (("HANG_SECONDS", 0.3), ("PROBE_INTERVAL", 0.01), ("STALL_SECONDS", 0.05)):
            self.enterContext(patch.object(runtime_tests, name, value))
        self.write_baselines()

    def write_baselines(self, **changes):
        """Each fake fixture save verified with the baseline the fake game reports, changed by `changes`."""
        baseline = make_fixtures.Session({"messages": []}, None, self.root / "baseline", self.game.port).baseline() | changes
        self.game.calls.clear()
        saves = ("ES228_Base", "ES228_KillmoveOff", "ES228_Apocrypha", "ES228_Window")
        verification, definitions = self.root / "verification.json", self.root / "definitions.json"
        verification.write_text(json.dumps({save: {"passed": True, "names": {}, "baseline": baseline} for save in saves}), encoding="utf-8")
        definitions.write_text(json.dumps({"fixtures": [{"save": save, "verify": []} for save in saves]}), encoding="utf-8")
        self.enterContext(patch.object(runtime_tests, "VERIFICATION", verification))
        self.enterContext(patch.object(runtime_tests, "DEFINITIONS", definitions))

    def run_cli(self, *arguments):
        fixtures = self.root / "fixtures.json"
        fixtures.write_text(json.dumps({"killmove-setting": {"save": "ES228_KillmoveOff", "expected_killmove": 0}}), encoding="utf-8")
        argv = ["runtime_tests.py", *arguments, "--fixtures", str(fixtures), "--out", str(self.root / "rows"),
                "--failures", str(self.root / "failures"), "--batches", str(self.root / "batches"), "--port", str(self.game.port)]
        with patch.object(sys, "argv", argv), patch("runtime_tests.time.sleep"), self.assertRaises(SystemExit) as exit:
            runtime_tests.main()
        return exit.exception.code

    def result(self):
        [path] = (self.root / "rows").glob("*/*/result.json")
        return json.loads(path.read_text(encoding="utf-8"))

    def bundle(self):
        [path] = (self.root / "failures").iterdir()
        return path, json.loads((path / "bundle.json").read_text(encoding="utf-8"))

    def row(self):
        return Row("standing", {"save": "ES228_Base"}, self.root / "row", self.game.port, False)


class FailureBundleTests(OfflineGame):
    def test_load_that_does_not_reproduce_the_fixture_baseline_fails_before_the_row_acts(self):
        self.write_baselines(gold=1000)
        self.assertEqual(self.run_cli("killmove-setting"), 1)
        path, bundle = self.bundle()
        self.assertEqual(bundle["failed_assertion"]["name"], "precondition ES228_KillmoveOff: gold")
        self.assertEqual((bundle["failed_assertion"]["actual"], bundle["failed_assertion"]["expected"]), (0, 1000))

    def test_failed_assertion_leaves_bundle_captured_before_teardown(self):
        self.assertEqual(self.run_cli("killmove-setting"), 1)
        result = self.result()
        self.assertEqual(result["status"], "fail")
        path, bundle = self.bundle()
        self.assertEqual(Path(result["bundle"]), path)
        self.assertTrue(path.name.startswith("killmove-setting-"))
        self.assertEqual(bundle["failed_assertion"]["name"], "player KillMove setting survives load")
        self.assertIsNotNone(bundle["last_step"])
        self.assertTrue((path / bundle["screenshot"]).is_file())
        state = bundle["state"]["values"]
        self.assertEqual(state["menus"]["openMenus"], ["HUD Menu"])
        self.assertEqual(state["scene"]["position"], [1.0, 2.0, 3.0])
        self.assertEqual(state["player"]["actorValues"]["health"]["current"], 90)
        self.assertEqual(state["killmove"], 1.0)
        for read in ("essential", "bleeding_out", "swimming", "controls.IsMovementControlsEnabled", "quest_stage",
                     "controller.GetRespawnPhase", "quest_variables", "native.IsPlayerRagdollSettled"):
            self.assertIn(read, state)
        self.assertEqual(bundle["state"]["errors"], {})
        failure_capture = next(index for index, (tool, args) in enumerate(self.game.calls)
                               if tool == "capture" and args["checkpointId"] == "failure")
        release = next(index for index, (tool, args) in enumerate(self.game.calls)
                       if tool == "input" and args == {"action": "releaseAll"})
        self.assertLess(failure_capture, release)

    def test_log_excerpts_hold_only_new_alerts_and_elder_souls_lines(self):
        self.run_cli("killmove-setting")
        expected_papyrus = ["[12/04/2026 - 02:10:11AM] error: Cannot call GetValue() on a None object", "stack:",
                            "\t[ElderSouls_Death_MainQuest (0E0DC56B)].ElderSouls_DeathScript.OnUpdate() - Line 12",
                            "[12/04/2026 - 02:10:13AM] ElderSouls: respawn phase 0"]
        path, bundle = self.bundle()
        for logs in (self.result()["logs"], bundle["logs"]):
            self.assertEqual(logs[0]["lines"], expected_papyrus)
            self.assertEqual(logs[1]["lines"], ["[info] death protection idle"])
        self.assertNotIn("from before the row", (path / "logs/log-Papyrus.0.log").read_text(encoding="utf-8"))
        self.assertEqual(bundle["crash_logs"], [])


class HangTests(OfflineGame):
    after_load = "hung"

    def test_unanswered_main_thread_ends_row_as_hang_without_teardown(self):
        self.assertEqual(self.run_cli("killmove-setting"), 1)
        self.assertEqual(self.result()["status"], "hang")
        _, bundle = self.bundle()
        self.assertEqual(bundle["status"], "hang")
        self.assertEqual(bundle["probe"]["health"]["pendingTasks"], 3)
        self.assertTrue(bundle["state"].startswith("not read"))
        self.assertEqual(bundle["logs"][1]["lines"], ["[info] death protection idle"])
        self.assertNotIn(("input", {"action": "releaseAll"}), self.game.calls)

    def test_quiet_wait_with_unanswered_probe_is_a_hang(self):
        row = self.row()
        self.game.state = "hung"
        with self.assertRaises(GameLost) as lost:
            row.until("Phase did not settle", lambda: False, timeout=10)
        self.assertEqual(lost.exception.verdict, "hang")


class CrashTests(OfflineGame):
    after_load = "exited"

    def test_exited_game_ends_row_as_crash_with_new_crash_logs(self):
        self.assertEqual(self.run_cli("killmove-setting"), 1)
        self.assertEqual(self.result()["status"], "crash")
        path, bundle = self.bundle()
        self.assertEqual(bundle["crash_logs"], ["crash-2026-12-04-02-10-14.log"])
        self.assertEqual((path / "crash/crash-2026-12-04-02-10-14.log").read_text(encoding="utf-8"), "Unhandled exception\n")
        self.assertTrue(bundle["state"].startswith("not read"))


class StallTests(OfflineGame):
    def test_quiet_row_with_responsive_game_waits_until_its_deadline(self):
        row = self.row()
        started = time.monotonic()
        with self.assertRaises(RowTimeout):
            row.until("Phase did not settle", lambda: False, timeout=0.4)
        self.assertGreaterEqual(time.monotonic() - started, 0.4)
        self.assertTrue(row.stalls)
        self.assertEqual({stall["verdict"] for stall in row.stalls}, {"responsive"})
        self.assertEqual(row.stalls[0]["step"], "Phase did not settle")

    def test_new_log_lines_are_progress_not_a_stall(self):
        row = self.row()

        def logging_predicate():
            with self.papyrus_log.open("a", encoding="utf-8") as log:
                log.write("ElderSouls: waiting\n")
            return False

        with self.assertRaises(RowTimeout):
            row.until("Phase did not settle", logging_predicate, timeout=0.3)
        self.assertEqual(row.stalls, [])


class LogCursorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.root / "Papyrus.0.log"
        self.log.write_text("error: old\n", encoding="utf-8")
        self.cursor = LogCursor(self.log, self.root / "copy.log")

    def append(self, text):
        with self.log.open("a", encoding="utf-8") as log:
            log.write(text)

    def test_cursor_reads_only_complete_new_lines(self):
        self.assertFalse(self.cursor.poll())
        self.append("warning: first\npartial error")
        self.assertTrue(self.cursor.poll())
        self.assertEqual(self.cursor.lines, ["warning: first"])
        self.append(" line\n")
        self.cursor.poll()
        self.assertEqual(self.cursor.lines, ["warning: first", "partial error line"])
        self.assertEqual((self.root / "copy.log").read_text(encoding="utf-8"), "warning: first\npartial error line\n")

    def test_cursor_restarts_when_the_log_shrinks(self):
        self.log.write_text("error: x\n", encoding="utf-8")
        self.cursor.poll()
        self.assertEqual(self.cursor.lines, ["error: x"])
        self.assertEqual(self.cursor.report()["restarts"], 1)


class BatchTests(unittest.TestCase):
    def test_all_rows_then_every_entry_capture(self):
        captures = [entry["capture"] for entry in json.loads(runtime_tests.ENTRY_REVIEW.read_text(encoding="utf-8"))["entries"]]
        items = batch_items([])
        self.assertEqual(items, [row for row in ROWS if row != "entry-shaders"] + [f"entry-shaders:{capture}" for capture in captures])
        self.assertEqual(batch_items(["fall", f"entry-shaders:{captures[1]}"]), ["fall", f"entry-shaders:{captures[1]}"])
        for invalid in ("no-such-row", "fall:E0001", "entry-shaders:E9999"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                batch_items([invalid])

    def test_batch_continues_after_failures_and_resumes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def run(*arguments):
                # --no-relaunch: a failed row would otherwise close and relaunch the real game through lane.py.
                return subprocess.run([sys.executable, str(Path(__file__).with_name("runtime_tests.py")), "--batch", *arguments,
                    "--no-relaunch", "--fixtures", str(root / "missing.json"), "--out", str(root / "rows"), "--batches", str(root / "batches")],
                    capture_output=True, text=True)

            self.assertEqual(run("standing", "fall").returncode, 1)
            self.assertEqual(run("standing", "fall", "--from", "fall").returncode, 1)
            first, resumed = sorted((root / "batches").iterdir())
            summary = json.loads((first / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual([(row["item"], row["verdict"]) for row in summary["rows"]], [("standing", "fail"), ("fall", "fail")])
            self.assertTrue(all(Path(row["result"]).is_file() for row in summary["rows"]))
            self.assertIn("| standing | fail |", (first / "summary.md").read_text(encoding="utf-8"))
            resumed = json.loads((resumed / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual([row["item"] for row in resumed["rows"]], ["fall"])


class RelaunchTests(OfflineGame):
    def batch_with(self, statuses, *arguments):
        """Run a faked batch; each row's statuses are consumed in order, so a rerun can report differently."""
        lane = []

        def run(command, **kwargs):
            if command[1].endswith("lane.py"):
                lane.append(command[2:])
                return subprocess.CompletedProcess(command, 0, "", "")
            status, end_phase = statuses[command[2]].pop(0)
            report = {"row": command[2], "status": status, "result": str(self.root / "result.json"), "end_phase": end_phase,
                      "bundle": None if status == "pass" else "bundle"}
            return subprocess.CompletedProcess(command, int(status != "pass"), json.dumps(report), "")

        self.game.at_main_menu = True
        # subprocess.run is faked, so lane.py never runs; only the guard in front of it is lifted.
        with patch("runtime_tests.subprocess.run", run), patch("runtime_tests.refuse_under_tests"):
            code = self.run_cli("--batch", *statuses, *arguments)
        [folder] = (self.root / "batches").iterdir()
        return code, lane, json.loads((folder / "summary.json").read_text(encoding="utf-8"))

    def test_hang_relaunches_through_lane_before_the_next_row(self):
        code, lane, summary = self.batch_with({"standing": [("hang", None), ("hang", None)], "fall": [("pass", 0)]})
        self.assertEqual(code, 1)
        relaunch = ["launch", "main", "--profile", "Dev - Classic", "--exe", "SKSE", "--wait", "menu", "--timeout", "600",
                    "--who", "death runner", "--doing", "death runner: fresh launch before the next row"]
        self.assertEqual(lane, [["launch", "main", "--close"], relaunch] * 2, "the relaunch waits through lane.py, which reports a crash")
        [standing, fall] = summary["rows"]
        self.assertEqual((standing["verdict"], standing["rerun"]["verdict"], standing["cause"]), ("hang", "hang", "reproduced"))
        self.assertEqual((fall["item"], fall["verdict"]), ("fall", "pass"))

    def test_failure_reruns_after_a_fresh_launch_and_names_leakage(self):
        code, lane, summary = self.batch_with({"standing": [("fail", 0), ("pass", 0)], "fall": [("pass", 0)]})
        self.assertEqual(code, 0, "a row that passes after a fresh launch is leakage, not a defect")
        self.assertEqual(len(lane), 2)
        self.assertEqual(summary["rows"][0]["cause"], "leakage")

    def test_row_ending_inside_a_respawn_gets_a_fresh_launch(self):
        code, lane, summary = self.batch_with({"standing": [("pass", 3)], "fall": [("pass", 0)]})
        self.assertEqual(code, 0)
        self.assertEqual(len(lane), 2)
        self.assertNotIn("rerun", summary["rows"][0])

    def test_no_relaunch_stops_with_the_resume_point(self):
        code, lane, summary = self.batch_with({"standing": [("hang", None)], "fall": [("pass", 0)]}, "--no-relaunch")
        self.assertEqual(code, 1)
        self.assertEqual(lane, [])
        self.assertEqual([row["item"] for row in summary["rows"]], ["standing"])
        self.assertIn("--from fall", summary["stopped"])

    def test_two_items_failing_the_same_way_stop_before_any_rerun(self):
        (self.root / "result.json").write_text(json.dumps({"error": "Main menu did not open after 90.0 s", "last_step": {"label": "menus"}}))
        code, lane, summary = self.batch_with({"standing": [("fail", 0), ("fail", 0)], "fall": [("fail", 0)], "knockback": [("pass", 0)]})
        self.assertEqual(code, 1)
        self.assertEqual([row["item"] for row in summary["rows"]], ["standing", "fall"], "knockback never runs")
        self.assertNotIn("rerun", summary["rows"][1], "the second identical failure is not rerun")
        self.assertEqual(len(lane), 2, "only standing's rerun relaunched")
        self.assertIn("--from fall", summary["stopped"])

    def test_a_test_run_cannot_reach_a_real_game(self):
        self.assertEqual(os.environ.get("ES_TESTING"), "1", "conftest.py or the guard's import under unittest marks every test run")
        session = make_fixtures.Session({"messages": []}, None, self.root / "session", 8921)
        attempts = {"runner DevBench call": lambda: runtime_evidence.call("inspect", {"kind": "state"}, self.root, "x", 8921),
                    "runner DevBench health": lambda: runtime_evidence.health(8921),
                    "generator DevBench call": lambda: session.call("inspect", {"kind": "state"}, "x"),
                    "batch relaunch": lambda: runtime_tests.relaunch(SimpleNamespace(profile="Dev - Classic", who="test"))}
        for name, attempt in attempts.items():
            with self.subTest(name), self.assertRaisesRegex(RuntimeError, "ES_TESTING=1"):
                attempt()
        self.assertTrue(runtime_evidence.call("inspect", {"kind": "state"}, self.root, "fake", self.game.port) is not None,
                        "a test's own fake DevBench port stays reachable")


class RuntimeContractTests(unittest.TestCase):
    def test_reference_requires_nonzero_identity(self):
        self.assertEqual(reference({"formId": "0xFF001234"}), {"form": "0xFF001234"})
        for invalid in (None, 0, False, "", {}, {"formId": "0x0"}, "an actor"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                reference(invalid)

    def test_boolean_cannot_satisfy_integer_assertion(self):
        row = Row.__new__(Row)
        row.assertions = []
        with self.assertRaises(AssertionError):
            row.check("phase", False, 0)

    def test_load_starts_at_the_main_menu_as_the_game_shows_it(self):
        # The menus DevBench listed at the main menu on 2026-12-04, after a loading menu that had not closed yet.
        main_menu = ["Mist Menu", "Fader Menu", "LockOnMenu", "Main Menu", "Cursor Menu"]
        for in_game in (True, False):
            row = Row.__new__(Row)
            row.assertions = []
            events = []
            row.papyrus = lambda *args: events.append(("papyrus", args))
            row.menus = Mock(side_effect=[["Main Menu", "Loading Menu"], main_menu, [], []])
            row.poll_logs = lambda: True
            row.query = lambda function: True if function == "IsInitialized" else 0
            states = iter([in_game])
            def invoke(tool, args, label):
                if tool != "inspect":
                    events.append((tool, args))
                return {"playerLoaded": next(states, True)}
            row.invoke = invoke
            row.fixture = {"save": "issue228-owned-bed"}
            row.preconditions = lambda save: events.append(("preconditions", save))
            with self.subTest(in_game=in_game), \
                    patch("runtime_tests.time.sleep", side_effect=lambda seconds: events.append(("sleep", seconds))):
                row.load("issue228-owned-bed")
                self.assertEqual(events[:4 if in_game else 2], [
                    *([("papyrus", ("Game", "QuitToMainMenu"))] if in_game else []), ("sleep", 0.1),
                    *([("sleep", 2.0)] if in_game else []),
                    ("game", {"action": "load", "name": "issue228-owned-bed"}),
                ], "a load under way delays the next one, the menu's Fader Menu does not; only a quit adds the settle")
                self.assertEqual(events[-1], ("preconditions", "issue228-owned-bed"), "preconditions are read right after the load")

    def test_attribution_rejects_synthetic_damage(self):
        row = Row.__new__(Row)
        row.name = "kill-melee"
        row.fixture = {"actions": {"stimulus": [{"tool": "console", "args": {"command": "player.damageav health 1000"}}]}}
        row.invoke = Mock()
        with self.assertRaises(ValueError):
            row.actions("stimulus")
        row.invoke.assert_not_called()

    def test_row_rejects_controller_event_substitution(self):
        row = Row.__new__(Row)
        row.name = "standing"
        row.fixture = {"actions": {"stimulus": [{"tool": "papyrus", "args": {"function": "BeginDeath"}}]}}
        row.invoke = Mock()
        with self.assertRaises(ValueError):
            row.actions("stimulus")
        row.invoke.assert_not_called()

    def test_bed_actions_run_before_sleep_observation(self):
        row = Row.__new__(Row)
        row.name = "interrupted-sleep"
        row.fixture = {"save": "real-fixture", "expected_checkpoint": {"kind": 1, "domain": -1}}
        row.assertions = []
        acted = False
        def actions(group):
            nonlocal acted
            acted = True
        row.actions = actions
        row.invoke = lambda tool, args, label: {"exe": "SkyrimSE.exe", "pid": 123}
        row.load = Mock()
        row.state = lambda label: {"kind": 1, "domain": -1, "source": "bed", "checkpoint": [1.0, 2.0, 3.0],
                                  "sleep_starts": 0, "sleep_stops": 0}
        def query(function):
            return {"GetSleepStartCount": int(acted), "GetSleepStopCount": int(acted),
                    "WasLastSleepInterrupted": True, "GetRespawnPhase": 0, "GetCheckpointKind": 1}[function]
        row.query = query
        row.until = lambda name, predicate, *args: self.assertTrue(predicate(), name)
        row.capture = Mock()
        processes = [{"ProcessId": 123, "ExecutablePath": str(Path(__file__).resolve().parents[3] / "MO2/Stock Game/SkyrimSE.exe")}]
        with patch("runtime_tests.instance_processes", return_value=processes):
            row.execute()

    def test_killmove_setting_fails_when_load_overrides_player_choice(self):
        row = Row.__new__(Row)
        row.assertions = []
        row.fixture = {"expected_killmove": 0, "killmove_observation_seconds": 0.05}
        row.global_value = lambda name: 0.0
        row.observe_killmove_setting()
        row.global_value = lambda name: 1.0
        with self.assertRaises(AssertionError):
            row.observe_killmove_setting()


    def test_missing_fixture_still_writes_fail_json_without_contacting_game(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            process = subprocess.run([sys.executable, str(Path(__file__).with_name("runtime_tests.py")), "standing",
                "--fixtures", str(root / "missing.json"), "--out", str(root / "rows")], capture_output=True, text=True)
            self.assertEqual(process.returncode, 1, process.stderr)
            results = list(root.glob("rows/standing/*/result.json"))
            self.assertEqual(len(results), 1)
            self.assertEqual(json.loads(results[0].read_text())["status"], "fail")

    def test_werebear_is_not_applicable_without_fixture_or_game(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            process = subprocess.run([sys.executable, str(Path(__file__).with_name("runtime_tests.py")), "werebear",
                "--fixtures", str(root / "missing.json"), "--out", str(root / "rows"), "--port", "1"], capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stderr)
            results = list(root.glob("rows/werebear/*/result.json"))
            self.assertEqual(len(results), 1)
            result = json.loads(results[0].read_text())
            self.assertEqual(result["status"], "not-applicable")
            self.assertIn("werebear form", result["reason"])
            self.assertNotIn("bundle", result)

    def test_wait_observes_a_real_response_before_next_action(self):
        row = Row.__new__(Row)
        row.name = "standing"
        row.fixture = {"actions": {"stimulus": [{"wait": {
            "tool": "menu", "args": {"action": "describe"}, "path": "messageBoxOpen", "equals": True,
        }}]}}
        row.invoke = Mock(return_value={"messageBoxOpen": True})
        row.until = lambda name, predicate, *args: self.assertTrue(predicate(), name)
        row.actions("stimulus")
        row.invoke.assert_called_once_with("menu", {"action": "describe"}, "stimulus-wait")

    def test_wait_refuses_repeated_mutation(self):
        row = Row.__new__(Row)
        row.name = "standing"
        row.fixture = {"actions": {"stimulus": [{"wait": {
            "tool": "menu", "args": {"action": "accept", "index": 0}, "path": "accepted", "equals": True,
        }}]}}
        row.invoke = Mock()
        with self.assertRaises(ValueError):
            row.actions("stimulus")
        row.invoke.assert_not_called()


    def test_owner_rows_follow_the_policy(self):
        import json
        policy = json.loads(Path(__file__).with_name("realm_policy.json").read_text(encoding="utf-8"))
        for owner in policy["recovery_owners"]:
            self.assertEqual(ROWS["owner-" + owner["key"]], "owner")

    def test_owner_requires_actual_combat(self):
        row = Row.__new__(Row)
        row.name = "owner-college-training"
        row.fixture = {"actions": {"stimulus": [{"tool": "console", "args": {"command": "player.damageav health 1000"}}]}}
        row.invoke = Mock()
        with self.assertRaises(ValueError):
            row.actions("stimulus")
        row.invoke.assert_not_called()

    def test_recovery_ownership_cannot_replace_its_engine_event(self):
        row = Row.__new__(Row)
        row.name = "college-withdrawn"
        row.fixture = {"actions": {"withdraw-training": [{"tool": "papyrus", "args": {"function": "SetRecoverySuspended"}}]}}
        row.invoke = Mock()
        with self.assertRaises(ValueError):
            row.actions("withdraw-training")
        row.invoke.assert_not_called()

    def test_owner_outcome_cannot_force_a_quest_stop(self):
        row = Row.__new__(Row)
        row.name = "owner-brawl"
        row.fixture = {"actions": {"owner-outcome": [{"tool": "papyrus", "args": {"action": "call", "function": "Stop"}}]}}
        row.invoke = Mock()
        with self.assertRaisesRegex(ValueError, "observe"):
            row.actions("owner-outcome")
        row.invoke.assert_not_called()

    def test_dead_victim_cannot_pass_a_kill_row(self):
        row = Row.__new__(Row)
        row.name = "kill-melee"
        row.fixture = {"victims": ["0x1234"]}
        row.papyrus = Mock(return_value=True)
        row.check = lambda label, actual, expected: self.assertIs(actual, expected)
        with self.assertRaises(AssertionError):
            row.live_victims()

    def test_duplicate_reference_is_not_a_simultaneous_kill(self):
        row = Row.__new__(Row)
        row.name = "kill-simultaneous"
        row.fixture = {"victims": ["0x14", "00000014"]}
        row.papyrus = Mock()
        with self.assertRaisesRegex(ValueError, "distinct"):
            row.live_victims()
        row.papyrus.assert_not_called()

    def test_live_names_are_the_kill_victims(self):
        row = Row.__new__(Row)
        row.names = {"victim": "0xFF000123"}
        row.fixture = {"victims": ["@victim"]}
        row.name = "kill-dot"
        row.papyrus = Mock(return_value=False)
        row.check = lambda *args: None
        self.assertEqual(row.live_victims(), [{"form": "0xFF000123"}])

    def test_prepare_action_binds_a_live_name(self):
        row = Row.__new__(Row)
        row.names = {"victim": "0xFF000123"}
        self.assertEqual(row.prepare_action({"self": {"form": "@victim"}})["self"]["form"], "0xFF000123")

    def test_kill_dot_stages_after_the_base_load(self):
        row = Row.__new__(Row)
        row.name = "kill-dot"
        row.fixture = {"save": "ES228_KillMatrix", "victims": ["0x1"], "actions": {"stimulus": [{}]}}
        row.apply_live_stage()
        self.assertEqual(row.fixture["save"], "ES228_Base")
        self.assertIn("stage", row.fixture["actions"])
        self.assertEqual(row.fixture["victims"], ["@victim"])

    def test_form_values_compare_by_formid_and_equal_numbers_match(self):
        row = Row.__new__(Row)
        row.assertions = []
        row.check("cell", {"formId": "0x0000961b", "scriptType": "Cell", "name": "Hall"}, {"formId": "0x0000961B", "scriptType": "Form"})
        with self.assertRaises(AssertionError):
            row.check("cell", {"formId": "0x0000961C"}, {"formId": "0x0000961B"})
        row.check("menu index", 14.0, 14)
        with self.assertRaises(AssertionError):
            row.check("flag", True, 1)

    def test_offline_check_names_every_missing_group_and_field(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixtures.json"
            path.write_text(json.dumps({
                "standing": {"save": "ES228_Base", "actions": {"stimulus": [{"capture": True}]}},
                "second-death": {"save": "ES228_Base", "actions": {"stimulus": [{"capture": True}]}},
                "apocrypha": {"save": "ES228_Apocrypha", "entry_domain": 0, "actions": {"stimulus": [{"capture": True}]}},
                "entry-shaders": {"save": "ES228_Base"}}), encoding="utf-8")
            problems = runtime_tests.check_fixtures(path, ["standing", "second-death", "apocrypha", "werebear", "guarded-door", "entry-shaders:E0001"])
        self.assertEqual(problems, {"second-death": ["second_gold", "actions.between-deaths"], "guarded-door": ["fixture"]})

    def test_entry_capture_loads_its_window_save(self):
        entry = json.loads(runtime_tests.ENTRY_REVIEW.read_text(encoding="utf-8"))["entries"][0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fixtures.json").write_text(json.dumps({"entry-shaders": {"save": "ES228_Base", "capture_saves": {entry["capture"]: "ES228_Window"}}}), encoding="utf-8")
            arguments = Mock(fixtures=root / "fixtures.json", out=root / "rows", failures=root / "failures", port=1, native=False)
            with patch.object(Row, "execute", side_effect=ValueError("no game")):
                result = runtime_tests.run_row("entry-shaders", entry["capture"], arguments)
        self.assertEqual(result["save"], "ES228_Window")

    def test_call_abandoned_by_a_load_screen_is_resent_but_a_ran_call_is_not(self):
        row = Row.__new__(Row)
        row.out, row.port = Path(tempfile.gettempdir()), 1
        row.probe = Mock(return_value=("responsive", {}))
        unstarted = RuntimeError('{"code": 504, "error": "main-thread task did not start; queued task abandoned before entry"}')
        with patch("runtime_tests.call", side_effect=[unstarted, unstarted, {"ok": True}]) as call:
            self.assertEqual(row.invoke("papyrus", {}, "label"), {"ok": True})
        self.assertEqual(call.call_count, 3)
        with patch("runtime_tests.call", side_effect=RuntimeError('{"code": 504, "error": "task timed out after it started"}')) as call, \
                self.assertRaises(RuntimeError):
            row.invoke("papyrus", {}, "label")
        self.assertEqual(call.call_count, 1)

    def test_captures_reuse_a_loaded_base_until_one_leaves_state_behind(self):
        outcomes = {"E1": ("manual", False), "E2": ("manual", True), "E3": ("fail", True), "E4": ("manual", False)}
        loaded = []

        def run_row(row, capture, args, reuse):
            loaded.append(reuse)
            status, left = outcomes[capture]
            return {"status": status, "left_state": left, "save": "ES228_Base"}

        with patch("runtime_tests.run_row", run_row):
            results = runtime_tests.run_captures(["E1", "E2", "E3", "E4"], None)
        self.assertEqual(len(results), 4)
        self.assertEqual(loaded, [None, "ES228_Base", None, None])

    def save_row(self, fixture, listings, state):
        """A save-family row whose game lists the given save folders in turn and answers getters from state."""
        row = Row.__new__(Row)
        row.name, row.fixture, row.assertions, row.manual_reason = "save-scroll", fixture, [], None
        row.out = Path(tempfile.mkdtemp())
        listings = iter(listings)
        def invoke(tool, args, label):
            if tool == "game" and args["action"] == "list":
                return {"saves": [{"name": name, "mtimeUnix": mtime} for name, mtime in next(listings).items()]}
            return {}
        row.invoke = invoke
        row.papyrus = lambda script, function, args=(), target=None: state[function]
        row.query = lambda function: state[function]
        row.resolve = lambda identity: {"form": "0x0A0083F4"}
        row.until = lambda name, predicate, *args: self.assertTrue(predicate(), name)
        row.capture = Mock()
        row.actions = Mock()
        return row

    def test_save_row_counts_saves_by_kind_and_ignores_untouched_files(self):
        before = {"Save3_A": 10, "Quicksave0_A": 10, "ES228_SaveBase": 10}
        after = dict(before, Save4_A=20, Quicksave0_A=20)
        fixture = {"save": "ES228_SaveBase", "actions": {"stimulus": [{}]},
                   "expect": {"numbered": 1, "quick": 1, "auto": 0, "other": 0, "blocked": True, "scroll": 0}}
        state = {"IsSaveRestricted": True, "IsSavePending": False, "IsSavingBlocked": True, "GetItemCount": 0}
        with patch("runtime_tests.time.sleep"):
            self.save_row(fixture, [before, after], state).save_row()
            fixture["expect"]["quick"] = 0
            with self.assertRaisesRegex(AssertionError, "new quick saves"):
                self.save_row(fixture, [before, after], state).save_row()

    def test_save_row_refuses_the_other_saving_mode(self):
        fixture = {"save": "ES228_SaveCollege", "restricted": False, "expect": {}}
        row = self.save_row(fixture, [], {"IsSaveRestricted": True})
        with self.assertRaisesRegex(AssertionError, "bRestrictSaving"):
            row.save_row()

    def test_tolerated_attempts_record_a_refused_save_and_strict_actions_raise(self):
        row = self.save_row({"actions": {"attempts": [{"tool": "game", "args": {"action": "save"}}]}}, [], {})
        def refuse(tool, args, label):
            raise RuntimeError("game failed: saving is disabled")
        row.invoke = refuse
        row.actions = Row.actions.__get__(row)
        row.actions("attempts", tolerate=True)
        attempts = json.loads((row.out / "attempts.json").read_text(encoding="utf-8"))
        self.assertIn("saving is disabled", attempts[0]["error"])
        with self.assertRaises(RuntimeError):
            row.actions("attempts")

    def test_training_dismissal_after_a_load_must_keep_gold_and_ranks(self):
        row = self.save_row({}, [{"Save4_A": 20}], {"IsSavingBlocked": True})
        row.load = Mock()
        menus = iter([["CustomMenu"], [], []])
        row.menus = lambda: next(menus)
        def invoke(tool, args, label):
            return {"value": True} if tool == "gfx" else {"saves": [{"name": "Save4_A", "mtimeUnix": 20}]} if tool == "game" else {}
        row.invoke = invoke
        gold = iter([500, 450])
        row.gold = lambda: next(gold)
        row.ranks = lambda: [15] * 18
        with patch("runtime_tests.time.sleep"), self.assertRaisesRegex(AssertionError, "escape keeps gold"):
            row.reload_save({"blocked": True, "dismiss": ["escape"]}, {"numbered": ["Save4_A"]})


if __name__ == "__main__":
    unittest.main()
