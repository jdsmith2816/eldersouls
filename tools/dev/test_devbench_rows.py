"""Run with python -m unittest discover -s tools/dev -p test_devbench_rows.py."""
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import devbench_rows
import lane


class LoadingGame(ThreadingHTTPServer):
    """A DevBench whose `game load` shows the loading menu after `begins` seconds and loads the player after `ends`.
    With `papyrus`, the load instead happens inside the fade: the player stays loaded with no loading menu, and
    only the Papyrus log's "Loading game..." and "VM is thawing..." lines mark it."""

    def __init__(self, menus: list[str], loaded: bool, begins: float, ends: float, papyrus: Path | None = None):
        self.before = {"playerLoaded": loaded, "openMenus": menus}
        self.requested = None

        def state() -> dict:
            elapsed = None if self.requested is None else time.monotonic() - self.requested
            if elapsed is None or elapsed < begins:
                return self.before
            if elapsed < ends and papyrus is None:
                return {"playerLoaded": False, "openMenus": ["Loading Menu"]}
            return {"playerLoaded": True, "openMenus": ["Fader Menu"] if elapsed < ends else []}

        def log(line: str) -> None:
            with papyrus.open("a", encoding="utf-8") as stream:
                stream.write(f"[12/04/2026 - 02:28:19PM] {line}\n")

        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                args = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
                tool = handler.path.rsplit("/", 1)[-1]
                if tool == "game" and args.get("action") == "load":
                    self.requested = time.monotonic()
                    if papyrus is not None:
                        for delay, line in ((begins, "Loading game..."), (ends, "VM is thawing...")):
                            threading.Timer(delay, log, [line]).start()
                    body = {"ok": True}
                elif tool == "inspect":
                    body = {"playerLoaded": state()["playerLoaded"]}
                else:
                    body = {"openMenus": state()["openMenus"]}
                data = json.dumps(body).encode()
                handler.send_response(200)
                handler.send_header("Content-Length", str(len(data)))
                handler.end_headers()
                handler.wfile.write(data)

            def log_message(handler, *args):
                pass

        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class LoadSaveTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.timings = self.root / "launch-timings.jsonl"
        self.logs = self.root / "logs"
        self.papyrus = self.logs / "Logs/Script/Papyrus.0.log"
        self.papyrus.parent.mkdir(parents=True)
        self.papyrus.write_text("[12/04/2026 - 02:20:00PM] VM is thawing...\n", encoding="utf-8")  # An earlier load's line.
        stack.enter_context(patch.object(lane, "ROOT", self.root))
        stack.enter_context(patch.object(lane, "TIMINGS", self.timings))
        stack.enter_context(patch.object(devbench_rows, "game_logs", lambda instance: self.logs))
        self.stack = stack
        launches = self.root / ".scratch" / "launch"
        launches.mkdir(parents=True)
        (launches / f"{devbench_rows.MAIN.name}-{'a' * 32}.vbs").write_text("")

    def load(self, game: LoadingGame) -> float:
        self.stack.callback(game.server_close)
        self.stack.callback(game.shutdown)
        row = devbench_rows.Row("row", self.root / "out", port=game.server_address[1], logs=())
        return row.load_save("Fixture")

    def records(self) -> list[dict]:
        return [json.loads(line) for line in self.timings.read_text(encoding="utf-8").splitlines()]

    def test_in_session_load_waits_for_the_load_to_begin_and_finish(self):
        seconds = self.load(LoadingGame([], loaded=True, begins=0.3, ends=0.6))
        self.assertGreaterEqual(seconds, 0.6)
        [record] = self.records()
        self.assertEqual((record["event"], record["save"], record["from_menu"], record["row"]),
                         ("load", "Fixture", False, "row"))
        self.assertEqual(record["session"], f"{devbench_rows.MAIN.name}-{'a' * 32}")

    def test_load_from_the_main_menu_is_marked_and_timed(self):
        seconds = self.load(LoadingGame(["Main Menu"], loaded=False, begins=0.1, ends=0.4))
        self.assertGreaterEqual(seconds, 0.4)
        self.assertTrue(self.records()[0]["from_menu"])

    def test_load_inside_the_fade_ends_when_papyrus_thaws(self):
        seconds = self.load(LoadingGame([], loaded=True, begins=0.3, ends=0.8, papyrus=self.papyrus))
        self.assertGreaterEqual(seconds, 0.8)

    def test_load_that_never_begins_is_stuck(self):
        with patch.object(devbench_rows, "LOAD_BEGIN_SECONDS", 0.5):
            with self.assertRaises(devbench_rows.LoadStuck):
                self.load(LoadingGame([], loaded=True, begins=60, ends=61))


class BatchTests(unittest.TestCase):
    """run_batch with row processes that print a canned result, as a runner's row process does."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))

    def batch(self, outcomes: dict[str, tuple[str, str, str]], restart=None) -> tuple[bool, dict]:
        """outcomes: item -> (status, error, last step label)."""
        def command(item: str) -> list[str]:
            status, error, label = outcomes[item]
            result = self.root / f"{item}.json"
            result.write_text(json.dumps({"error": error, "last_step": {"label": label}}), encoding="utf-8")
            report = json.dumps({"status": status, "bundle": None, "result": str(result)})
            return [sys.executable, "-c", f"print({report!r})"]

        folder = self.root / "batch"
        passed = devbench_rows.run_batch(list(outcomes), command, folder, 60, restart)
        return passed, json.loads((folder / "summary.json").read_text(encoding="utf-8"))

    def test_two_items_failing_the_same_way_stop_the_batch(self):
        passed, summary = self.batch({
            "a": ("fail", "Incomplete VM response at frame 11825", "Actor.Dismount"),
            "b": ("fail", "Incomplete VM response at frame 12011", "Actor.Dismount"),
            "c": ("pass", None, "done")})
        self.assertFalse(passed)
        self.assertEqual([row["item"] for row in summary["rows"]], ["a", "b"])
        self.assertIn("a and b failed the same way", summary["stopped"])
        self.assertTrue(summary["stopped"].endswith("resume with --from b"))

    def test_different_failures_and_a_pass_between_keep_going(self):
        passed, summary = self.batch({
            "a": ("fail", "the player dismounted: expected False, got True", "Actor.IsOnMount"),
            "b": ("fail", "the bar shows underwater: expected True, got False", "breath"),
            "c": ("pass", None, "done"),
            "d": ("fail", "the bar shows underwater: expected True, got False", "breath")})
        self.assertFalse(passed)
        self.assertEqual(len(summary["rows"]), 4)
        self.assertIsNone(summary["stopped"])

    def test_a_stuck_load_relaunches_before_the_next_item(self):
        restarts = []
        passed, summary = self.batch({
            "a": ("stuck", "Load stuck: The load of ES228_Base did not begin", "load ES228_Base"),
            "b": ("pass", None, "done")}, restart=lambda: restarts.append(True))
        self.assertEqual(restarts, [True])
        self.assertEqual([row["verdict"] for row in summary["rows"]], ["stuck", "pass"])


class SlotTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.queue = root / "queue.json"
        stack.enter_context(patch.object(lane, "QUEUE", self.queue))
        self.launches = []
        stack.enter_context(patch.object(devbench_rows, "lane", lambda *arguments, **_: self.launches.append(arguments)))

    def claim(self, who: str, held: bool) -> None:
        now = time.time()
        self.queue.write_text(json.dumps([{"who": who, "instance": "MO2", "slot": lane.game_slot(devbench_rows.MAIN),
                                           "held": held, "since": now, "heartbeat": now}]), encoding="utf-8")

    def test_launch_refuses_without_the_slot(self):
        self.claim("Other", held=True)
        with self.assertRaisesRegex(RuntimeError, r"Runner does not hold .*lane\.py claim main --who Runner --wait"):
            devbench_rows.launch("Dev - Classic", "Runner")
        self.assertEqual(self.launches, [])

    def test_launch_passes_who_when_it_holds_the_slot(self):
        self.claim("Runner", held=True)
        devbench_rows.launch("Dev - Classic", "Runner")
        [arguments] = self.launches
        self.assertEqual(arguments[arguments.index("--who") + 1], "Runner")


if __name__ == "__main__":
    unittest.main()
