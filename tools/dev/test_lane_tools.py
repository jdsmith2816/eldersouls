"""Lane tools close before the game and MO2 without forced termination."""
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from contextlib import redirect_stdout

import lane


class ToolCloseTests(unittest.TestCase):
    def setUp(self):
        self.target = Path("classic").resolve()
        self.tool = {"Name": "Synthesis.exe", "ProcessId": 10,
                     "ExecutablePath": str(self.target / "tools/Synthesis/Synthesis.exe")}

    def test_process_scope_excludes_other_lanes_and_game(self):
        rows = [self.tool,
                {"Name": "CreationKit.exe", "ProcessId": 11,
                 "ExecutablePath": str(self.target / "Stock Game/CreationKit.exe")},
                {"Name": "Synthesis.exe", "ProcessId": 12,
                 "ExecutablePath": str(self.target.with_name("classic-other") / "tools/Synthesis.exe")},
                {"Name": "SkyrimSE.exe", "ProcessId": 13,
                 "ExecutablePath": str(self.target / "Stock Game/SkyrimSE.exe")},
                {"Name": "ModOrganizer.exe", "ProcessId": 14,
                 "ExecutablePath": str(self.target / "ModOrganizer.exe")},
                {"Name": "Unknown.exe", "ProcessId": 15, "ExecutablePath": None}]
        with patch.object(lane.subprocess, "run", return_value=Mock(stdout=json.dumps(rows))):
            self.assertEqual(lane.tool_processes(self.target), rows[:2])

    def test_graceful_tool_exit(self):
        with patch.object(lane, "tool_processes", side_effect=[[self.tool], [self.tool], []]), \
                patch.object(lane, "post_close") as close, patch.object(lane.time, "sleep"):
            lane.close_tools(self.target)
        close.assert_called_once_with(10)

    def test_tool_timeout_leaves_game_and_mo2_untouched(self):
        with patch.object(lane, "close_processes", return_value=[]), \
                patch.object(lane, "tool_processes", return_value=[self.tool]), \
                patch.object(lane, "post_close") as close, \
                patch.object(lane.time, "monotonic", side_effect=[0, 16]), \
                patch.object(lane, "process_action") as action, \
                patch.object(lane, "devbench_quit") as quit_game:
            with self.assertRaisesRegex(ValueError, "Synthesis.exe.*PID 10"):
                lane.close_instance(self.target)
        close.assert_called_once_with(10)
        action.assert_not_called()
        quit_game.assert_not_called()

    def test_tools_close_before_game_and_mo2(self):
        events = []
        with patch.object(lane, "close_processes", side_effect=[[{}], [{}], [], []]), \
                patch.object(lane, "close_tools", side_effect=lambda _: events.append("tools")), \
                patch.object(lane, "devbench_quit", side_effect=lambda _: events.append("game")), \
                patch.object(lane, "wait_closed", return_value=True), \
                patch.object(lane, "process_action", side_effect=lambda *args: events.append("mo2")), \
                redirect_stdout(io.StringIO()):
            lane.close_instance(self.target)
        self.assertEqual(events, ["tools", "game", "mo2"])


if __name__ == "__main__":
    unittest.main()
