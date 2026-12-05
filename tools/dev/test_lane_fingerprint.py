"""Run with python -m unittest discover -s tools/dev -p test_lane_fingerprint.py."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import lane


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.target = self.root / "MO2"
        self.profile = self.target / "profiles" / "Example"
        self.profile.mkdir(parents=True)
        (self.target / "ModOrganizer.ini").write_text("[General]\nselected_profile=Example\n")
        self.put(self.profile / "plugins.txt", b"# header\n*Second.esp\n*First.esp\nDisabled.esp\n")
        self.put(self.profile / "loadorder.txt", b"Skyrim.esm\nFirst.esp\nDisabled.esp\nSecond.esp\n")
        self.put(self.profile / "modlist.txt", b"+High\n+Low\n-Off\n")
        stack.enter_context(patch.object(lane, "ROOT", self.root))
        self.queue = self.root / "queue.json"
        self.queue.write_text(json.dumps([{"held": True, "instance": "MO2", "who": "Tester"}]))
        stack.enter_context(patch.object(lane, "QUEUE", self.queue))
        stack.enter_context(patch.object(lane, "TIMINGS", self.root / "timings.jsonl"))

    def put(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_mo2_winners_hash_later_priority_mod_and_overwrite_in_load_order(self):
        for origin in ("Low", "High", "Off"):
            self.put(self.target / "mods" / origin / "SKSE/Plugins/Test.dll", origin.encode())
            self.put(self.target / "mods" / origin / "First.esp", origin.encode())
        self.put(self.target / "overwrite" / "SKSE/Plugins/Other.DLL", b"overwrite")
        second = self.put(self.target / "overwrite" / "Second.esp", b"second")
        self.put(self.target / "Stock Game/Data/Skyrim.esm", b"master")
        result = lane.launch_fingerprint(self.target, None, "Tester")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["profile"], "Example")
        self.assertEqual(result["who"], "Tester")
        dll = next(item for item in result["skse_plugins"] if item["name"] == "Test.dll")
        self.assertEqual((dll["origin"], dll["sha256"]), ("High", hashlib.sha256(b"High").hexdigest()))
        self.assertEqual([item["name"] for item in result["game_plugins"]],
                         ["Skyrim.esm", "First.esp", "Second.esp"])
        self.assertEqual(result["game_plugins"][1]["origin"], "High")
        self.assertEqual(result["game_plugins"][2]["path"], str(second))
        self.assertEqual(result["profile_files"]["modlist.txt"]["sha256"],
                         hashlib.sha256(b"+High\n+Low\n-Off\n").hexdigest())

    def test_flat_hashes_deployed_bytes_not_the_source_mod(self):
        self.put(self.target / "lane.toml", b'kind = "flat"\nprofile = "Example"\n')
        deployed = self.target / "Profile"
        deployed.mkdir()
        for name in ("plugins.txt", "loadorder.txt", "modlist.txt"):
            self.put(deployed / name, (self.profile / name).read_bytes())
        dll = self.put(self.target / "Game/Data/SKSE/Plugins/Test.dll", b"deployed")
        self.put(self.target / "Game/Data/First.esp", b"first")
        self.put(self.target / "Game/Data/Second.esp", b"second")
        self.put(self.target / "mods/High/SKSE/Plugins/Test.dll", b"not deployed")
        result = lane.launch_fingerprint(self.target, None, "Tester")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["skse_plugins"][0]["path"], str(dll))
        self.assertEqual(result["skse_plugins"][0]["sha256"], hashlib.sha256(b"deployed").hexdigest())
        self.assertEqual(result["skse_plugins"][0]["origin"], str(self.target / "Game/Data"))
        self.assertEqual([item["name"] for item in result["game_plugins"]], ["First.esp", "Second.esp"])

    def test_missing_plugin_and_unreadable_file_are_recorded_without_losing_other_hashes(self):
        self.put(self.target / "mods/High/First.esp", b"first")
        self.put(self.target / "mods/High/SKSE/Plugins/Test.dll", b"dll")
        digest = lane.hashlib.file_digest
        def fail_dll(stream, algorithm):
            if stream.name.endswith("Test.dll"):
                raise OSError("file locked")
            return digest(stream, algorithm)
        with patch.object(lane.hashlib, "file_digest", side_effect=fail_dll):
            result = lane.launch_fingerprint(self.target, "Example", "Tester")
        self.assertEqual(len(result["errors"]), 2)
        self.assertIn("file locked", result["skse_plugins"][0]["error"])
        self.assertEqual(result["game_plugins"][0]["sha256"], hashlib.sha256(b"first").hexdigest())
        self.assertIn("no provider", result["game_plugins"][1]["error"])

    def test_each_launch_writes_a_distinct_fingerprint_linked_from_its_timing(self):
        self.put(self.target / "mods/High/First.esp", b"first")
        self.put(self.target / "mods/High/Second.esp", b"second")
        with patch.object(lane.subprocess, "Popen") as start, redirect_stdout(io.StringIO()):
            for _ in range(2):
                lane.run_minimized(self.target, ["ModOrganizer.exe", "-p", "Example"], self.target)
                lane.record(self.target, "launch", time.time())
        self.assertEqual(start.call_count, 2)
        events = [json.loads(line) for line in lane.TIMINGS.read_text().splitlines()]
        self.assertNotEqual(events[0]["session"], events[1]["session"])
        for event in events:
            path = Path(event["fingerprint"])
            result = json.loads(path.read_text())
            self.assertEqual(path.name, event["session"] + ".json")
            self.assertEqual(result["session"], event["session"])
            self.assertEqual(result["who"], "Tester")
            self.assertEqual(result["profile"], "Example")
            self.assertEqual(result["errors"], [])

    def test_fingerprint_failure_records_an_error_and_still_starts_the_launch(self):
        with patch.object(lane, "launch_fingerprint", side_effect=OSError("access denied")), \
                patch.object(lane.subprocess, "Popen") as start, redirect_stdout(io.StringIO()):
            lane.run_minimized(self.target, ["ModOrganizer.exe", "-p", "Example"], self.target)
        start.assert_called_once()
        result = json.loads(next((self.root / ".scratch/launch-fingerprints").glob("*.json")).read_text())
        self.assertEqual(result["errors"], ["OSError: access denied"])
        self.assertEqual(result["who"], "Tester")
        self.assertEqual(result["profile"], "Example")

    def test_unwritable_fingerprint_does_not_block_the_launch(self):
        self.put(self.root / ".scratch/launch-fingerprints", b"not a directory")
        with patch.object(lane.subprocess, "Popen") as start, redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()) as errors:
            lane.run_minimized(self.target, ["ModOrganizer.exe"], self.target)
        start.assert_called_once()
        self.assertIn("Launch fingerprint could not be written", errors.getvalue())

    def test_older_flat_deploy_records_the_missing_modlist_and_keeps_plugin_hashes(self):
        self.put(self.target / "lane.toml", b'kind = "flat"\nprofile = "Example"\n')
        for name in ("plugins.txt", "loadorder.txt"):
            self.put(self.target / "Profile" / name, (self.profile / name).read_bytes())
        self.put(self.target / "Game/Data/First.esp", b"first")
        self.put(self.target / "Game/Data/Second.esp", b"second")
        result = lane.launch_fingerprint(self.target, None, "Tester")
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("modlist.txt", result["errors"][0])
        self.assertEqual(result["game_plugins"][0]["sha256"], hashlib.sha256(b"first").hexdigest())


if __name__ == "__main__":
    unittest.main()
