"""Run with python -m unittest discover -s tools/dev -p test_lane_queue.py."""
from contextlib import ExitStack, redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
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

    def fake_processes(self, instance=None):
        return [process for process in self.processes
                if instance is None or Path(process["ExecutablePath"]).is_relative_to(instance)]

    def game(self, path: Path):
        self.processes.append({"Name": "SkyrimSE.exe", "ProcessId": len(self.processes) + 1, "ExecutablePath": str(path)})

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
        self.assertIn("claim MO2 --who B --wait", output)
        code, output = self.run_lane("launch", "main", "--exe", "SKSE", "--who", "Unqueued")
        self.assertEqual(code, 1, "an agent that never claimed cannot jump the queue")
        self.launch.assert_not_called()
        self.assertEqual(self.run_lane("launch", "main", "--exe", "SKSE", "--who", "A")[0], 0)
        self.launch.assert_called_once()
        self.assertEqual(self.run_lane("launch", "main", "--close", "--who", "B"), (0, ""), "only the holder releases")
        self.assertIn("holder: A", self.queue())
        self.assertEqual(self.run_lane("launch", "main", "--close", "--who", "A"), (0, "A released the MO2 slot.\n"))
        self.assertEqual(self.run_lane("claim", "main", "--who", "B")[0], 0)
        self.assertEqual(self.run_lane("launch", "flat", "--flat", "--who", "C")[0], 0, "an unclaimed flat lane is free")

    def test_wait_blocks_until_first_in_line_and_the_game_is_gone(self):
        self.run_lane("claim", "main", "--who", "A")
        self.game(self.main / "Stock Game" / "SkyrimSE.exe")
        self.sleeps = [lambda: self.run_lane("release", "main", "--who", "A"),  # A left its game running
                       lambda: self.processes.clear()]
        code, output = self.run_lane("claim", "main", "--who", "B", "--wait")
        self.assertEqual(code, 0)
        self.assertEqual(output.splitlines(), [
            "B is queued for the MO2 slot behind A on MO2, holding since "
            f"{lane.datetime.fromtimestamp(self.now):%H:%M}, heartbeat 0 min ago.",
            "B is first for the MO2 slot, but an unclaimed game or MO2 runs there; waiting for it to close.",
            "B holds the MO2 slot."])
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


if __name__ == "__main__":
    unittest.main()
