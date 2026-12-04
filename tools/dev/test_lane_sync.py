"""Run with python -m unittest discover -s tools/dev -p test_lane_sync.py."""
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import lane
import creation_kit


class LaneMoveTests(unittest.TestCase):
    """`sync` never mirrors over a reference or another list or runtime without --force, and `swap` and `rename`
    keep recorded sources and GPU preferences on the instances they belong to. Instances are temporary folders;
    the GPU preferences are a dict standing in for the registry."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.main = self.instance(self.root / "MO2", 8921)
        self.lanes = self.root / "lanes"
        self.runtimes = {}
        self.mirrored = []
        self.other = str(self.root.parent / "Other" / "Game.exe")
        self.preferences = {self.other: "GpuPreference=2;"}
        for name, value in (("MAIN", self.main), ("LANES", self.lanes), ("SHARED", self.main / "downloads"),
                            ("SYNC_LOG", self.root / ".scratch" / "lane-sync.log")):
            stack.enter_context(patch.object(lane, name, value))
        stack.enter_context(patch.object(lane, "instance_processes", lambda instance=None: []))
        stack.enter_context(patch.object(lane, "runtime", lambda target: self.runtimes.get(target)))
        stack.enter_context(patch.object(lane, "mirror", lambda target, data: self.mirrored.append(target)))
        stack.enter_context(patch.object(creation_kit, "UserGpuPreferences", lambda: self.preferences))
        stack.enter_context(patch.object(creation_kit, "ROOT", self.root))
        self.deployment = self.root / ".scratch" / "facegen" / "editor-deployment"
        stack.enter_context(patch.object(creation_kit, "EDITOR_DEPLOYMENT", self.deployment))

    def instance(self, path: Path, port: int, **record) -> Path:
        (path / lane.CONFIG).parent.mkdir(parents=True)
        (path / lane.CONFIG).write_text(json.dumps({"port": port}), encoding="utf-8")
        (path / "ModOrganizer.exe").write_text("", encoding="utf-8")
        (path / "ModOrganizer.ini").write_text(
            f"[General]\ngamePath=@ByteArray({str(path / 'Stock Game').replace(chr(92), chr(92) * 2)})\n",
            encoding="utf-8")
        if record:
            lane.save_metadata(path, {"port": port, "last_sync": "", "size_bytes": 0, **record})
        return path

    def run_lane(self, *arguments) -> tuple[int, str]:
        output = io.StringIO()
        with patch.object(sys, "argv", ["lane.py", *arguments]), redirect_stdout(output), \
                patch.object(sys, "stderr", output):
            try:
                lane.main()
            except SystemExit as exit:
                return exit.code or 0, output.getvalue()
        return 0, output.getvalue()

    def test_sync_refuses_a_reference_lane_until_forced_and_logs_the_reason(self):
        original = self.instance(self.lanes / "original", 8920, source=str(self.main), reference=True)
        code, output = self.run_lane("sync", "original")
        self.assertEqual((code, self.mirrored), (1, []))
        self.assertIn("original is a reference lane", output)
        self.assertEqual(self.run_lane("sync", "original", "--force", "rebuild from scratch")[0], 0)
        self.assertEqual(self.mirrored, [original])
        self.assertIn("forced sync of original from", lane.SYNC_LOG.read_text(encoding="utf-8"))
        self.assertIn("reason: rebuild from scratch", lane.SYNC_LOG.read_text(encoding="utf-8"))

    def test_sync_refuses_another_runtime(self):
        gt = self.instance(self.lanes / "gt", 8922, source=str(self.main))
        self.runtimes.update({gt: "1.5.97", self.main: "1.6.1170"})
        code, output = self.run_lane("sync", "gt")
        self.assertEqual((code, self.mirrored), (1, []))
        self.assertIn("gt runs 1.5.97", output)
        self.runtimes[gt] = "1.6.1170"
        self.assertEqual(self.run_lane("sync", "gt")[0], 0)
        self.assertEqual(self.mirrored, [gt])
        self.assertFalse(lane.SYNC_LOG.exists())

    def test_sync_refuses_another_list(self):
        self.instance(self.lanes / "gt", 8922, source=str(self.main), role="original")
        code, output = self.run_lane("sync", "gt")
        self.assertEqual((code, self.mirrored), (1, []))
        self.assertIn("holds the original list", output)

    def test_a_lane_without_a_source_never_syncs(self):
        self.instance(self.lanes / "original", 8920, source="", role="original")
        code, output = self.run_lane("sync", "original", "--force", "anyway")
        self.assertEqual((code, self.mirrored), (1, []))
        self.assertIn("records no source", output)

    def test_swap_records_lineage_and_moves_gpu_preferences(self):
        classic = self.instance(self.lanes / "classic", 8923, source=str(self.main))
        gt = self.instance(self.lanes / "gt", 8922, source=str(self.main), role="original")
        main_ck = str(self.main / "Stock Game" / "CreationKit.exe")
        lane_ck = str(classic / "Stock Game" / "CreationKit.exe")
        self.preferences.update({main_ck: "GpuPreference=1;", lane_ck: "GpuPreference=2;"})
        with redirect_stdout(io.StringIO()):
            lane.swap(classic, self.main)
        # The old MO2 now sits at lanes/classic: it copies nothing, keeps MO2's list, and the lane that mirrored it follows.
        moved = lane.metadata(classic)
        self.assertEqual((moved["source"], moved["role"], moved["port"]), ("", "classic", 8921))
        self.assertEqual(lane.metadata(self.main)["source"], str(classic))
        self.assertEqual(lane.metadata(gt)["source"], str(classic))
        self.assertEqual(self.preferences, {self.other: "GpuPreference=2;",
                                            lane_ck: "GpuPreference=1;", main_ck: "GpuPreference=2;"})

    def test_rename_moves_sources_and_gpu_preferences(self):
        old = self.instance(self.lanes / "authoring", 8923, source=str(self.main))
        gt = self.instance(self.lanes / "gt", 8922, source=str(old))
        self.preferences[str(old / "Stock Game" / "CreationKit.exe")] = "GpuPreference=1;"
        new = self.lanes / "ck"
        with redirect_stdout(io.StringIO()):
            lane.rename(old, new)
        self.assertEqual(lane.metadata(gt)["source"], str(new))
        self.assertEqual(self.preferences, {self.other: "GpuPreference=2;",
                                            str(new / "Stock Game" / "CreationKit.exe"): "GpuPreference=1;"})

    def test_editor_records_follow_swap_and_rename(self):
        authoring = self.instance(self.lanes / "authoring", 8923, source=str(self.main))
        other = self.instance(self.lanes / "other", 8924, source=str(self.main))
        for instance, payload in ((self.main, "main"), (authoring, "authoring"), (other, "other")):
            record = self.deployment / instance.relative_to(self.root)
            (record / "originals").mkdir(parents=True)
            (record / "manifest.json").write_text(payload)
            (record / "originals" / "dependency.dll").write_text(payload)
        with redirect_stdout(io.StringIO()):
            lane.swap(authoring, self.main)
            lane.rename(authoring, self.lanes / "renamed")
        for relative, payload in (("MO2", "authoring"), ("lanes/renamed", "main"), ("lanes/other", "other")):
            record = self.deployment / relative
            self.assertEqual((record / "manifest.json").read_text(), payload)
            self.assertEqual((record / "originals" / "dependency.dll").read_text(), payload)
        self.assertFalse((self.deployment / "lanes" / "authoring").exists())

    def test_swap_moves_a_single_editor_record_without_leaving_one_behind(self):
        authoring = self.instance(self.lanes / "authoring", 8923, source=str(self.main))
        record = self.deployment / "MO2"
        record.mkdir(parents=True)
        (record / "manifest.json").write_text("editor")
        with redirect_stdout(io.StringIO()):
            lane.swap(self.main, authoring)
        self.assertFalse(record.exists())
        self.assertEqual((self.deployment / "lanes/authoring/manifest.json").read_text(), "editor")


class RuntimeTests(unittest.TestCase):
    def test_runtime_reads_the_game_executables_file_version(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            (target / "Stock Game").mkdir()
            self.assertIsNone(lane.runtime(target))
            shutil.copy2(sys.executable, target / "Stock Game" / "SkyrimSE.exe")
            self.assertRegex(lane.runtime(target), rf"^{sys.version_info.major}\.{sys.version_info.minor}\.\d+$")


if __name__ == "__main__":
    unittest.main()
