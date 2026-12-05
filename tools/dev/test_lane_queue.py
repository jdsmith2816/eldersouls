"""Run with python -m unittest discover -s tools/dev -p test_lane_queue.py."""
from contextlib import ExitStack, contextmanager, redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import lane


class QueueTests(unittest.TestCase):
    """`lane.py claim`, `release` and `queue` hand the game slot from agent to agent in FIFO order, and `launch`
    honours the holder. Processes are fakes; the queue lives in a temporary folder."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.main = self.root / "MO2"
        self.main.mkdir()
        for name in ("ModOrganizer.ini", "ModOrganizer.exe"):
            (self.main / name).write_text("[Settings]\n", encoding="utf-8")
        (self.root / "lanes" / "flat" / "Game").mkdir(parents=True)
        (self.root / "lanes" / "flat" / "lane.toml").write_text('kind = "flat"\nprofile = "P"\n', encoding="utf-8")
        self.log = self.root / ".scratch" / "game-queue.log"
        self.now = 1_000_000.0
        self.processes = []
        self.created = {}
        self.pid_error = set()
        stack.enter_context(patch.object(lane, "process_created", self.fake_created))
        self.sleeps = []
        for name, value in (("QUEUE", self.root / ".scratch" / "game-queue.json"), ("QUEUE_LOG", self.log),
                            ("STATUS", self.root / ".scratch" / "ingame-status.txt"),
                            ("TIMINGS", self.root / "launch-timings.jsonl"),
                            ("MAIN", self.main), ("LANES", self.root / "lanes")):
            stack.enter_context(patch.object(lane, name, value))
        stack.enter_context(patch.object(lane, "instance_processes", self.fake_processes))
        stack.enter_context(patch.object(lane.time, "time", lambda: self.now))
        stack.enter_context(patch.object(lane.time, "sleep", lambda seconds: self.sleeps.pop(0)()))
        self.launch = stack.enter_context(patch.object(lane, "launch"))
        self.launch_flat = stack.enter_context(patch.object(lane, "launch_flat"))
        stack.enter_context(patch.object(lane, "refuse_under_tests"))
        stack.enter_context(patch.object(lane, "devbench_port", return_value=8921))
        self.view = stack.enter_context(patch.object(lane, "devbench_view", return_value=None))
        self.task = stack.enter_context(patch.object(lane, "devbench_task_frame", return_value=None))
        for lane_name in ("gt", "original"):
            target = self.root / "lanes" / lane_name
            target.mkdir()
            for name in ("ModOrganizer.ini", "ModOrganizer.exe"):
                (target / name).write_text("[Settings]\n", encoding="utf-8")

    def fake_created(self, pid):
        if pid in self.pid_error:
            raise PermissionError("cannot inspect owner")
        return self.created.get(pid)

    def fake_processes(self, instance=None):
        return [process for process in self.processes
                if instance is None or process.get("ExecutablePath")
                and Path(process["ExecutablePath"]).is_relative_to(instance)]

    def game(self, path: Path | None, name="SkyrimSE.exe"):
        pid = len(self.processes) + 1
        self.processes.append({"Name": name, "ProcessId": pid, "ExecutablePath": str(path) if path else None})
        self.created[pid] = self.now - 120

    def run_lane(self, *arguments) -> tuple[int, str]:
        output = io.StringIO()
        with patch.object(sys, "argv", ["lane.py", *arguments]), redirect_stdout(output), \
                patch.object(sys, "stderr", output):
            try:
                lane.main()
            except SystemExit as exit:
                return exit.code or 0, output.getvalue()
        return 0, output.getvalue()

    def queue(self) -> str:
        return self.run_lane("queue")[1]

    def test_claims_are_served_first_come_first_served(self):
        self.assertEqual(self.run_lane("claim", "main", "--who", "A"), (0, "A holds the MO2 slot.\n"))
        code, output = self.run_lane("claim", "main", "--who", "B")
        self.assertEqual(code, 3)
        self.assertIn("B is queued for the MO2 slot behind A on MO2, holding", output)
        self.assertEqual(self.run_lane("claim", "main", "--who", "C")[0], 3)
        self.assertEqual(self.run_lane("claim", "flat", "--who", "D")[0], 0, "a flat lane is its own slot")
        self.assertEqual(self.run_lane("release", "main", "--who", "A"), (0, "A released the MO2 slot.\n"))
        self.assertEqual(self.run_lane("claim", "main", "--who", "C")[0], 3, "C stays behind B")
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 0)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 0, "claiming again keeps the slot")
        lines = self.queue().splitlines()
        self.assertEqual([line.split(":")[0].strip() for line in lines],
                         ["MO2 slot", "holder", "1", "flat lane flat slot", "holder"])
        self.assertIn("C on MO2, queued", lines[2])

    def test_launch_refuses_another_agents_slot_and_close_releases_it(self):
        self.run_lane("claim", "main", "--who", "A")
        self.run_lane("claim", "main", "--who", "B")
        code, output = self.run_lane("launch", "main", "--exe", "SKSE", "--who", "B")
        self.assertEqual(code, 1)
        self.assertIn("MO2 is claimed by A", output)
        self.assertIn("claim main --who B --wait", output)
        code, output = self.run_lane("launch", "main", "--exe", "SKSE", "--who", "Unqueued")
        self.assertEqual(code, 1, "an agent that never claimed cannot jump the queue")
        self.launch.assert_not_called()
        self.assertEqual(self.run_lane("launch", "main", "--exe", "SKSE", "--who", "A")[0], 0)
        self.launch.assert_called_once()
        self.assertEqual(self.run_lane("launch", "main", "--close", "--who", "B"), (0, ""), "only the holder releases")
        self.assertIn("holder: A", self.queue())
        self.assertEqual(self.run_lane("launch", "main", "--close", "--who", "A"), (0, "A released the MO2 slot.\n"))
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 0)
        self.assertEqual(self.run_lane("launch", "flat", "--flat", "--who", "C")[0], 1)
        self.run_lane("claim", "flat", "--who", "C")
        self.assertEqual(self.run_lane("launch", "flat", "--flat", "--who", "C")[0], 0)

    def test_keep_claim_close_blocks_the_next_owner_until_release(self):
        for target, flags in (("main", ()), ("flat", ("--flat",))):
            with self.subTest(target=target):
                self.assertEqual(self.run_lane("claim", target, "--who", "A")[0], 0)
                self.assertEqual(self.run_lane("claim", target, "--who", "B")[0], 3)
                self.game((self.main if target == "main" else self.root / "lanes" / target) /
                          ("Stock Game" if target == "main" else "Game") / "SkyrimSE.exe")
                closing = self.launch if target == "main" else self.launch_flat
                closing.side_effect = lambda *args: self.processes.clear()
                self.now += lane.STALE + 1
                self.assertEqual(self.run_lane("launch", target, *flags, "--close", "--who", "A",
                                               "--keep-claim")[0], 0)
                self.assertEqual(self.processes, [])
                self.assertIn("holder: A", self.queue())
                self.assertEqual(self.run_lane("claim", target, "--who", "B")[0], 3)
                self.assertEqual(self.run_lane("launch", target, *flags, "--who", "B")[0], 1)
                self.assertEqual(self.run_lane("release", target, "--who", "A")[0], 0)
                self.assertEqual(self.run_lane("claim", target, "--who", "B")[0], 0)
                self.assertEqual(self.run_lane("launch", target, *flags, "--who", "B")[0], 0)
                self.run_lane("release", target, "--who", "B")

    def test_keep_claim_refreshes_after_close_and_retains_stale_force_rules(self):
        self.run_lane("claim", "main", "--who", "A")
        self.run_lane("claim", "main", "--who", "B")

        def close(*args):
            self.now += lane.STALE + 1

        self.launch.side_effect = close
        self.assertEqual(self.run_lane("launch", "main", "--close", "--who", "A", "--keep-claim")[0], 0)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B", "--force", "restore stalled")[0], 1)
        self.now += lane.STALE + 1
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 3)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B", "--force", "restore stalled")[0], 0)

    def test_keep_claim_requires_close_and_the_held_claim(self):
        self.run_lane("claim", "main", "--who", "A")
        self.run_lane("claim", "main", "--who", "B")
        for args in (("--who", "A"), ("--close",), ("--close", "--who", "B"),
                     ("--close", "--who", "Missing")):
            with self.subTest(args=args):
                self.assertEqual(self.run_lane("launch", "main", *args, "--keep-claim")[0], 1)
        self.launch.assert_not_called()
        self.assertIn("holder: A", self.queue())

    def test_failed_keep_claim_close_retains_the_claim(self):
        self.run_lane("claim", "main", "--who", "A")
        self.launch.side_effect = ValueError("game did not close")
        self.assertEqual(self.run_lane("launch", "main", "--close", "--who", "A", "--keep-claim")[0], 1)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 3)
        self.assertIn("holder: A", self.queue())

    def test_wait_blocks_until_first_in_line_and_the_game_is_gone(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.sleeps = [lambda: self.run_lane("release", "main", "--who", "A"),  # A left its game running
                       lambda: self.processes.clear()]
        code, output = self.run_lane("claim", "main", "--who", "B", "--wait")
        self.assertEqual(code, 0)
        lines = output.splitlines()
        self.assertIn("B is queued for the MO2 slot behind A", lines[0])
        self.assertIn("an unclaimed game or MO2 runs there (SkyrimSE.exe PID 1 in MO2)", lines[1])
        self.assertEqual(lines[2], "B holds the MO2 slot.")
        self.assertEqual(self.sleeps, [])

    def test_a_flat_lane_game_does_not_hold_the_mo2_slot(self):
        self.game(self.root / "lanes" / "flat" / "Game" / "SkyrimSE.exe")
        self.assertEqual(self.run_lane("claim", "main", "--who", "A")[0], 0)
        self.assertEqual(self.run_lane("claim", "flat", "--who", "B")[0], 3)

    def test_coordinator_moves_an_agent_to_the_front(self):
        for who in ("A", "B", "C"):
            self.run_lane("claim", "main", "--who", who)
        self.run_lane("queue", "--front", "C")
        self.assertIn("moved C to the front", self.log.read_text(encoding="utf-8"))
        self.assertEqual(self.run_lane("claim", "main", "--who", "C")[0], 3, "the holder keeps the slot")
        self.run_lane("release", "main", "--who", "A")
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 3)
        self.assertEqual(self.run_lane("claim", "main", "--who", "C")[0], 0)
        self.assertEqual(self.run_lane("queue", "--front", "Nobody")[0], 1)

    def test_a_stale_claim_is_taken_only_with_force_and_a_logged_reason(self):
        self.run_lane("claim", "main", "--who", "A")
        self.now += lane.STALE - 60
        code, output = self.run_lane("claim", "main", "--who", "B", "--force", "A went quiet")
        self.assertEqual(code, 1, "a recent heartbeat is not stale")
        self.assertIn("--force takes only", output)
        self.now += 120
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.assertEqual(self.run_lane("claim", "main", "--who", "B", "--force", "A went quiet")[0], 1,
                         "a running game keeps its holder")
        self.processes.clear()
        code, output = self.run_lane("claim", "main", "--who", "B")
        self.assertEqual(code, 3, "no --force, no takeover")
        self.assertIn("No heartbeat from A for 15 minutes", output)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B", "--force", "A's session ended"),
                         (0, "B holds the MO2 slot.\n"))
        log = self.log.read_text(encoding="utf-8")
        self.assertIn("B forced out A on MO2, holding since", log)
        self.assertTrue(log.rstrip().endswith("from the MO2 slot: A's session ended"), log)

    def test_main_menu_idle_time_is_not_the_agent_heartbeat(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.view.return_value = (False, {"Main Menu"})
        self.assertNotIn("IDLE", self.queue())
        self.now += 300
        self.assertNotIn("IDLE", self.queue(), "the threshold is strictly more than five minutes")
        self.now += 1
        self.run_lane("claim", "main", "--who", "A")
        output = self.queue()
        self.assertIn("heartbeat 0 min ago", output)
        self.assertIn("IDLE: main menu, no loaded save for 5+ min", output)
        self.assertIn("holder: A", output, "a warning never revokes the claim")

    def test_loaded_unknown_loading_and_restarted_games_reset_idle_time(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        for interruption in ((True, {"HUD Menu"}), None, (False, {"Loading Menu", "Main Menu"})):
            self.view.return_value = (False, {"Main Menu"})
            self.queue()
            self.now += 301
            self.view.return_value = interruption
            output = self.queue()
            self.assertNotIn("IDLE", output)
            if interruption is None:
                self.assertIn("game state unknown", output)
            self.view.return_value = (False, {"Main Menu"})
            self.assertNotIn("IDLE", self.queue(), "new menu observations start a new interval")
        self.now += 301
        self.created[99] = self.now
        self.processes[0]["ProcessId"] = 99
        self.assertNotIn("IDLE", self.queue(), "a new game process starts a new interval")
        self.processes.clear()
        self.now += 301
        self.assertNotIn("IDLE", self.queue(), "a closed game is not an idle game")

    def test_a_flat_holder_is_probed_without_probing_waiters(self):
        self.run_lane("claim", "flat", "--who", "A")
        self.game(self.root / "lanes" / "flat" / "Game" / "SkyrimSE.exe")
        self.run_lane("claim", "flat", "--who", "B")
        self.view.return_value = (False, {"Main Menu"})
        self.queue()
        self.assertEqual(self.view.call_count, 1)
        self.now += 301
        output = self.queue()
        self.assertIn("holder: A", output)
        self.assertEqual(output.count("IDLE"), 1)

    def test_release_is_idempotent(self):
        self.assertEqual(self.run_lane("release", "main", "--who", "A"), (0, "A has no place in the MO2 queue.\n"))
        self.assertEqual(self.queue(), "No claims.\n")

    def test_the_shared_queue_is_refused_under_tests(self):
        with patch.object(lane, "QUEUE", lane.ROOT / ".scratch" / "game-queue.json"):
            with self.assertRaisesRegex(RuntimeError, "ES_TESTING=1"):
                lane.show_queue(None)

    def test_empty_queue_never_authorizes_a_launch(self):
        for target, flags in (("main", ()), ("gt", ()), ("original", ()), ("flat", ("--flat",))):
            with self.subTest(target=target):
                self.assertEqual(self.run_lane("launch", target, *flags, "--who", "A")[0], 1)
        self.assertEqual(self.run_lane("launch", "main")[0], 1)
        self.launch.assert_not_called()
        self.launch_flat.assert_not_called()

    def test_every_mo2_lane_requires_the_shared_claim(self):
        self.run_lane("claim", "gt", "--who", "A")
        for target in ("main", "original", "gt"):
            self.assertEqual(self.run_lane("launch", target, "--who", "B")[0], 1)
            self.assertEqual(self.run_lane("launch", target, "--who", "A")[0], 0)
        self.assertEqual(self.run_lane("claim", "original", "--who", "B")[0], 3)

    def test_one_shot_claim_survives_cli_and_orchestrating_subprocess_exit(self):
        self.created[500] = self.now
        with patch.object(lane.os, "getpid", return_value=500):
            self.assertEqual(self.run_lane("claim", "main", "--who", "A")[0], 0)
        self.created.clear()
        self.now += 60
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 3)
        self.assertEqual(self.run_lane("launch", "main", "--who", "A")[0], 0)

    def test_proven_owner_death_and_pid_reuse_free_the_slot(self):
        for reused in (False, True):
            with self.subTest(reused=reused):
                self.created[500] = self.now - 10
                self.assertEqual(self.run_lane("claim", "main", "--who", "A", "--owner-pid", "500")[0], 0)
                if reused:
                    self.created[500] += 1
                else:
                    self.created.pop(500)
                code, output = self.run_lane("claim", "main", "--who", "B")
                self.assertEqual(code, 0)
                self.assertIn("owner PID 500 exited or was reused", output)
                self.assertIn("automatically", self.log.read_text(encoding="utf-8"))
                self.run_lane("release", "main", "--who", "B")

    def test_owner_death_never_transfers_a_running_game(self):
        self.created[500] = self.now
        self.run_lane("claim", "main", "--who", "A", "--owner-pid", "500")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.created.pop(500)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 3)
        self.now += lane.STALE + 1
        self.assertEqual(self.run_lane("claim", "main", "--who", "B", "--force", "dead driver")[0], 1)
        self.assertIn("ABANDONED GAME", self.queue())
        self.assertIn("holder: A", self.queue())
        self.processes.clear()
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 0)

    def test_unreadable_owner_uses_heartbeat_not_eviction(self):
        self.created[500] = self.now
        self.run_lane("claim", "main", "--who", "A", "--owner-pid", "500")
        self.pid_error.add(500)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 3)
        self.assertEqual(self.run_lane("launch", "main", "--who", "A")[0], 0)
        self.now += lane.STALE + 1
        self.assertEqual(self.run_lane("claim", "main", "--who", "B", "--force", "unreadable owner")[0], 0)

    def test_owner_registration_rejects_dead_or_finite_claim_pid(self):
        self.assertEqual(self.run_lane("claim", "main", "--who", "A", "--owner-pid", "500")[0], 1)
        self.created[500] = self.now
        with patch.object(lane.os, "getpid", return_value=500):
            self.assertEqual(self.run_lane("claim", "main", "--who", "A", "--owner-pid", "500")[0], 1)
        self.assertEqual(self.queue(), "No claims.\n")

    def test_launch_refresh_keeps_the_original_driver_identity(self):
        self.created[500] = self.now
        self.run_lane("claim", "main", "--who", "A", "--owner-pid", "500")
        self.run_lane("launch", "original", "--who", "A")
        self.run_lane("claim", "gt", "--who", "A")
        self.created.pop(500)
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 0)

    def test_queue_lists_unclaimed_games_mo2_paths_and_ages(self):
        self.game(self.root / "lanes" / "gt" / "Stock Game" / "SkyrimSE.exe")
        self.game(self.root / "lanes" / "gt" / "ModOrganizer.exe", "ModOrganizer.exe")
        self.game(self.root / "lanes" / "flat" / "Game" / "SkyrimSE.exe")
        self.game(None)
        output = self.queue()
        self.assertEqual(output.count("  game:"), 4)
        self.assertIn("SkyrimSE.exe PID 1 in gt, UNCLAIMED, up 2 min, game state unknown", output)
        self.assertIn("ModOrganizer.exe PID 2 in gt, UNCLAIMED, up 2 min, menu idle not applicable", output)
        self.assertIn("SkyrimSE.exe PID 3 in flat, UNCLAIMED", output)
        self.assertIn("SkyrimSE.exe PID 4 in an unknown folder, UNCLAIMED", output)
        self.assertIn("!!! UNCLAIMED GAME in the MO2 slot", output)
        self.assertIn("!!! UNCLAIMED GAME in the flat lane flat slot", output)
        self.assertEqual(self.run_lane("claim", "original", "--who", "A")[0], 3)

    def test_same_pid_new_game_and_unreadable_age_do_not_accumulate_idle(self):
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.view.return_value = (False, {"Main Menu"})
        self.queue()
        self.now += lane.MENU_IDLE + 1
        self.created[1] = self.now
        self.assertNotIn("IDLE", self.queue())
        self.pid_error.add(1)
        output = self.queue()
        self.assertIn("age unknown", output)
        self.assertIn("main menu, duration unknown", output)
        self.assertNotIn("IDLE", output)

    def test_idle_claim_never_passes_normal_waiters_even_after_front(self):
        self.run_lane("claim", "main", "--who", "Holder")
        self.run_lane("claim", "main", "--who", "Idle", "--priority", "idle")
        self.run_lane("claim", "original", "--who", "Normal")
        self.run_lane("queue", "--front", "Idle")
        self.run_lane("release", "main", "--who", "Holder")
        self.assertEqual(self.run_lane("claim", "gt", "--who", "Idle")[0], 3)
        self.assertEqual(self.run_lane("claim", "main", "--who", "Normal")[0], 0)
        self.assertEqual(self.run_lane("claim", "main", "--who", "Idle", "--force", "idle skips nobody")[0], 1)

    def test_idle_holder_gets_exact_json_yield_api_and_releases_for_normal(self):
        self.assertEqual(self.run_lane("claim", "main", "--who", "Idle", "--priority", "idle")[0], 0)
        self.assertEqual(self.run_lane("should-yield", "gt", "--who", "Idle"), (0, "[]\n"))
        self.assertEqual(self.run_lane("should-yield", "main", "--who", "Missing")[0], 1)
        self.run_lane("claim", "original", "--who", "Normal")
        self.run_lane("claim", "main", "--who", "OtherIdle", "--priority", "idle")
        self.run_lane("claim", "flat", "--who", "Flat")
        self.assertEqual(self.run_lane("should-yield", "main", "--who", "Idle"), (3, '["Normal"]\n'))
        self.assertIn("[YIELD: a normal claim exists]", self.queue())
        self.run_lane("release", "main", "--who", "Idle")
        self.assertEqual(self.run_lane("claim", "main", "--who", "OtherIdle")[0], 3)
        self.assertEqual(self.run_lane("claim", "main", "--who", "Normal")[0], 0)
        self.assertEqual(self.run_lane("should-yield", "main", "--who", "Normal"), (0, "[]\n"))

    def test_idle_claim_uses_a_slot_that_priority_work_leaves_free(self):
        self.run_lane("claim", "flat", "--who", "Flat")
        self.assertEqual(self.run_lane("claim", "main", "--who", "Idle", "--priority", "idle")[0], 0)
        self.assertEqual(self.run_lane("should-yield", "main", "--who", "Idle"), (0, "[]\n"))
        self.run_lane("claim", "original", "--who", "Normal")
        self.assertEqual(self.run_lane("should-yield", "main", "--who", "Idle"), (3, '["Normal"]\n'))

    def test_dead_normal_waiter_does_not_make_idle_holder_yield(self):
        self.run_lane("claim", "main", "--who", "Idle", "--priority", "idle")
        self.created[500] = self.now
        self.run_lane("claim", "main", "--who", "Normal", "--owner-pid", "500")
        self.created.pop(500)
        output, errors = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["lane.py", "should-yield", "main", "--who", "Idle"]), \
                redirect_stdout(output), patch.object(sys, "stderr", errors):
            with self.assertRaises(SystemExit) as exit:
                lane.main()
        self.assertEqual(exit.exception.code, 0)
        self.assertEqual(output.getvalue(), "[]\n")
        self.assertIn("automatically", errors.getvalue())

    def test_idle_grant_and_normal_arrival_are_serialized(self):
        original_lock, original_processes = lane.file_lock, lane.slot_processes
        idle_check, normal_at_lock, finish_check = threading.Event(), threading.Event(), threading.Event()
        result, errors = {}, []

        @contextmanager
        def observed_lock(path):
            if threading.current_thread().name == "normal":
                normal_at_lock.set()
            with original_lock(path):
                yield

        def paused_check(target):
            if threading.current_thread().name == "idle":
                idle_check.set()
                if not finish_check.wait(5):
                    raise AssertionError("normal claim did not arrive")
            return original_processes(target)

        def take(who, priority):
            try:
                target = self.main if priority == "idle" else self.root / "lanes" / "original"
                result[who] = lane.claim(target, who, priority=priority)[0]
            except BaseException as error:
                errors.append(error)

        with patch.object(lane, "file_lock", observed_lock), patch.object(lane, "slot_processes", paused_check):
            low = threading.Thread(target=take, args=("Idle", "idle"), name="idle", daemon=True)
            normal = threading.Thread(target=take, args=("Normal", "normal"), name="normal", daemon=True)
            low.start()
            try:
                self.assertTrue(idle_check.wait(5))
                normal.start()
                self.assertTrue(normal_at_lock.wait(5))
                self.assertNotIn("Normal", result, "normal cannot enter while idle checks and grants")
            finally:
                finish_check.set()
                low.join(5)
                if normal.ident is not None:
                    normal.join(5)
        self.assertFalse(low.is_alive())
        self.assertFalse(normal.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(result, {"Idle": True, "Normal": False})
        self.assertEqual(self.run_lane("should-yield", "main", "--who", "Idle"), (3, '["Normal"]\n'))

    def test_an_active_loaded_game_is_not_flagged(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.view.return_value = (True, {"HUD Menu"})
        frames = iter(range(1, 100))
        self.task.side_effect = lambda port: next(frames)
        self.queue()
        self.now += lane.GAME_IDLE + 1
        output = self.queue()
        self.assertNotIn("IDLE", output)
        self.assertIn("in game", output)
        self.assertIn("holder: A", output)

    def test_a_loaded_game_with_no_tool_activity_is_flagged_after_three_minutes(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.view.return_value = (True, {"HUD Menu"})
        calls = {"n": 0}

        def frame(port):
            calls["n"] += 1
            step = (calls["n"] - 1) // 2
            return 10 + step + (calls["n"] - 1) % 2

        self.task.side_effect = frame
        self.assertNotIn("IDLE", self.queue())
        self.now += lane.GAME_IDLE
        self.assertNotIn("IDLE", self.queue(), "the threshold is strictly more than three minutes")
        self.now += 1
        output = self.queue()
        self.assertIn("IDLE: in game, no tool activity for 3 min", output)
        self.assertNotIn("main menu", output)
        self.assertIn("holder: A", output, "a warning never revokes the claim")
        self.assertNotIn("released", output)

    def test_an_unknown_activity_signal_is_not_idle(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.view.return_value = (True, {"HUD Menu"})
        self.task.return_value = None
        self.queue()
        self.now += lane.GAME_IDLE + 1
        output = self.queue()
        self.assertIn("in game", output)
        self.assertNotIn("IDLE", output)

    def test_a_restarted_game_resets_the_tool_idle_timer(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.view.return_value = (True, {"HUD Menu"})
        self.task.return_value = 40
        self.queue()
        self.now += 100
        self.queue()
        self.created[1] = self.now
        self.now += 100
        self.assertNotIn("IDLE", self.queue(), "a new creation time starts a new interval")
        self.now += lane.GAME_IDLE + 1
        output = self.queue()
        self.assertIn("IDLE: in game, no tool activity for 3 min", output)
        self.assertIn("holder: A", output)


if __name__ == "__main__":
    unittest.main()
