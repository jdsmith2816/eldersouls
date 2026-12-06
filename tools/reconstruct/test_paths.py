import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths


class InstanceProcessesTests(unittest.TestCase):
    def inventory(self, value, instance=None):
        with patch.object(paths.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(value))) as query:
            result = paths.instance_processes(instance)
        return result, query.call_args.args[0][-1]

    def test_query_requests_and_preserves_process_identity(self):
        process = {"Name": "SkyrimSE.exe", "ProcessId": 42,
                   "ExecutablePath": str(paths.ROOT / "MO2" / "Stock Game" / "SkyrimSE.exe"),
                   "CreationDate": "/Date(1700000000000)/", "ParentProcessId": 17}
        result, command = self.inventory([process], paths.ROOT / "MO2")
        self.assertEqual(result, [process])
        for field in ("Name", "ProcessId", "ExecutablePath", "CreationDate", "ParentProcessId"):
            self.assertIn(field, command)

    def test_scope_keeps_unreadable_paths_and_excludes_other_instances(self):
        inside = {"ProcessId": 1, "ExecutablePath": str(paths.ROOT / "MO2" / "ModOrganizer.exe")}
        outside = {"ProcessId": 2, "ExecutablePath": str(paths.ROOT / "lanes" / "other" / "SkyrimSE.exe")}
        unreadable = {"ProcessId": 3, "ExecutablePath": None, "CreationDate": None, "ParentProcessId": 2}
        result, _ = self.inventory([inside, outside, unreadable], paths.ROOT / "MO2")
        self.assertEqual(result, [inside, unreadable])

    def test_single_process_and_empty_inventory(self):
        process = {"ProcessId": 42, "ExecutablePath": None}
        for value, expected in ((process, [process]), ([], [])):
            with self.subTest(value=value):
                self.assertEqual(self.inventory(value)[0], expected)

    def test_query_failure_propagates(self):
        with patch.object(paths.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "query")):
            with self.assertRaises(subprocess.CalledProcessError):
                paths.instance_processes()


if __name__ == "__main__":
    unittest.main()
