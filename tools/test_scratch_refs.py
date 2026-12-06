"""Scratch purge checks retain concrete tracked and live scratch script references."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import scratch_refs


class ScratchReferences(unittest.TestCase):
    def test_text_paths_globs_and_windows_separators(self):
        rows = scratch_refs.references("guide.md", '`python .scratch/build-*/run.py`\nKeep `.scratch\\saved data\\inputs` intact.\n')
        patterns = {row.pattern for row in rows}
        self.assertIn(".scratch/build-*/run.py", patterns)
        self.assertIn(".scratch/saved data/inputs", patterns)
        self.assertFalse(any(scratch_refs.overlaps(row.pattern, ".scratch/build-next") for row in rows))
        self.assertFalse(any(scratch_refs.overlaps(row.pattern, ".scratch/unrelated") for row in rows))

    def test_python_joins_and_dynamic_paths(self):
        rows = scratch_refs.references("build.py", '''ROOT / ".scratch" / "preserved" / "in.bin"
Path(".scratch") / "cache" / filename
ROOT / ".scratch" / f"batch-{name}" / "out"
''')
        patterns = {row.pattern for row in rows}
        self.assertIn(".scratch/preserved/in.bin", patterns)
        self.assertIn(".scratch/cache/*", patterns)
        self.assertIn(".scratch/batch-*/out", patterns)

    def test_component_matching_avoids_prefix_collisions_and_handles_recursive_globs(self):
        self.assertFalse(scratch_refs.overlaps(".scratch/save/file", ".scratch/saves"))
        self.assertFalse(scratch_refs.overlaps(".scratch/**/input?.bin", ".scratch/new/deep"))
        self.assertFalse(scratch_refs.overlaps(".scratch/*", ".scratch/unmentioned"))
        self.assertTrue(scratch_refs.overlaps(".scratch/save/**/input?.bin", ".scratch/save/deep"))
        self.assertTrue(scratch_refs.overlaps(".scratch/save/file", ".scratch"))
        self.assertFalse(scratch_refs.overlaps(".scratch", ".scratch/unmentioned"))

    def test_file_mode_matches_named_files_without_holding_all_directory_children(self):
        target = ".scratch/cache/deep/result.sqlite"
        self.assertTrue(scratch_refs.overlaps(target, target, file=True))
        self.assertTrue(scratch_refs.overlaps(".scratch/cache/deep/*.sqlite", target, file=True))
        self.assertTrue(scratch_refs.overlaps(".scratch/cache/**/result.*", target, file=True))
        self.assertTrue(scratch_refs.overlaps(".scratch/cache/**", target, file=True))
        self.assertFalse(scratch_refs.overlaps(".scratch/cache/deep/other.sqlite", target, file=True))
        self.assertFalse(scratch_refs.overlaps(".scratch/cache", target, file=True))
        self.assertFalse(scratch_refs.overlaps(".scratch/cache/*", target, file=True))
        self.assertTrue(scratch_refs.overlaps(".scratch/cache", target))
        self.assertTrue(scratch_refs.overlaps(target, ".scratch/cache"))

    def test_cli_scans_tracked_files_and_live_scripts_but_not_repository_copies(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "guide.md").write_text("Keep `.scratch/preserve/in.bin`.\nDirectory `.scratch/cache`. Named `.scratch/cache/keep.bin`. Pattern `.scratch/cache/*.json`.\n")
            subprocess.run(["git", "add", "guide.md"], cwd=root, check=True)
            scratch = root / ".scratch"
            scratch.mkdir()
            (scratch / "helper.py").write_text('data = ".scratch/live-input/in.bin"\n')
            copied_tools = scratch / "head-tree" / "tools"
            copied_tools.mkdir(parents=True)
            (scratch / "head-tree" / "AGENTS.md").write_text("Repository copy.\n")
            (copied_tools / "scratch_refs.py").write_text('data = ".scratch/copy-only/in.bin"\n')
            (copied_tools / "test_scratch_refs.py").write_text('template = ".scratch/**/input?.bin"\n')
            (root / "templates.md").write_text('`.scratch/*` and `.scratch/**/input?.bin`\n')
            subprocess.run(["git", "add", "templates.md"], cwd=root, check=True)
            (scratch / "output.md").write_text(".scratch/not-a-script/in.bin\n")
            (root / "untracked.md").write_text(".scratch/untracked/in.bin\n")
            with patch.object(scratch_refs, "ROOT", root), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(scratch_refs.main(["--check", "preserve"]), 1)
                self.assertIn("guide.md:1:", out.getvalue())
                self.assertEqual(scratch_refs.main(["--check", "cache/keep.bin", "--file"]), 1)
                self.assertEqual(scratch_refs.main(["--check", "cache/result.json", "--file"]), 1)
                self.assertEqual(scratch_refs.main(["--check", "cache/unnamed.bin", "--file"]), 0)
                self.assertEqual(scratch_refs.main(["--check", "cache"]), 1)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/source-new"]), 0)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/live-input"]), 1)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/copy-only"]), 0)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/head-tree"]), 0)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/anything"]), 0)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/untracked"]), 0)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/not-a-script"]), 0)
                self.assertEqual(scratch_refs.main(["--check", str(root / ".scratch/preserve")]), 1)


if __name__ == "__main__":
    unittest.main()
