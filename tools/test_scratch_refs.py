"""Scratch purge checks include tracked docs, scratch scripts, and unresolved globs."""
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
        self.assertTrue(any(scratch_refs.overlaps(row.pattern, ".scratch/build-next") for row in rows))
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
        self.assertTrue(scratch_refs.overlaps(".scratch/**/input?.bin", ".scratch/new/deep"))
        self.assertTrue(scratch_refs.overlaps(".scratch/save/file", ".scratch"))
        self.assertFalse(scratch_refs.overlaps(".scratch", ".scratch/unmentioned"))

    def test_cli_scans_tracked_files_and_scratch_scripts_not_other_scratch_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "guide.md").write_text("Keep `.scratch/preserve/in.bin`.\n")
            subprocess.run(["git", "add", "guide.md"], cwd=root, check=True)
            scratch = root / ".scratch"
            scratch.mkdir()
            (scratch / "helper.py").write_text('data = ".scratch/source-*/in.bin"\n')
            (scratch / "output.md").write_text(".scratch/not-a-script/in.bin\n")
            (root / "untracked.md").write_text(".scratch/untracked/in.bin\n")
            with patch.object(scratch_refs, "ROOT", root), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(scratch_refs.main(["--check", "preserve"]), 1)
                self.assertIn("guide.md:1:", out.getvalue())
                self.assertEqual(scratch_refs.main(["--check", ".scratch/source-new"]), 1)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/untracked"]), 0)
                self.assertEqual(scratch_refs.main(["--check", ".scratch/not-a-script"]), 0)
                self.assertEqual(scratch_refs.main(["--check", str(root / ".scratch/preserve")]), 1)


if __name__ == "__main__":
    unittest.main()
