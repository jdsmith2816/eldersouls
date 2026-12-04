"""Repository checks and the hook must inspect the selected commit content."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CommitChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.git("init", "-q")
        for name in ("tools/check_paths.py", "tools/hooks/check_commit.py", "tools/upgrade/fixes.py",
                     "tools/upgrade/install_tools.py", "tools/reconstruct/paths.py", "tools/reconstruct/game_guard.py"):
            self.write(name, (ROOT / name).read_bytes())
        for folder in ("upgrade", "reconstruct"):
            for source in (ROOT / "tools" / folder).glob("*.py"):
                self.write(f"tools/{folder}/{source.name}", source.read_bytes())
        self.write(".gitignore", "tools/local.toml\nignored/\n*.dat\nprivate.index\n")
        self.write("tools/local.toml", '[wording]\navoid = [{pattern="amber*", reason="Use the approved color."}]\n')
        self.stage()

    def git(self, *args, input=None, env=None):
        return subprocess.run(["git", *args], cwd=self.root, env=env or self.env, input=input,
                              capture_output=True, check=True).stdout

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode() if isinstance(text, str) else text)

    def stage(self):
        self.git("add", "--all")

    def check(self, *args, env=None):
        return subprocess.run([sys.executable, "tools/check_paths.py", *args], cwd=self.root,
                              env=env or self.env, capture_output=True, text=True)

    def hook(self, env=None):
        return subprocess.run([sys.executable, "tools/hooks/check_commit.py"], cwd=self.root,
                              env=env or self.env, capture_output=True, text=True)

    def ledger(self, reference="patch.py"):
        self.write("patch.py", "pass\n")
        self.write("tools/upgrade/fixes.toml", '''schema_version = 1
[[fix]]
id = "sample"
mod = "Sample"
version = "1"
problem = "Wrong output."
symptom = "Wrong output."
fix = "Correct output."
apply = "Run patch.py."
classification = "pre-existing bug"
status = "applied"
recheck = "Check upstream."
affected = ["sample"]
repo_paths = ["''' + reference + '''"]
evidence = ["patch.py"]
[fix.nexus]
mod = 1
file = 1
''')

    def test_worktree_scans_tracked_and_new_text_but_not_ignored_or_vendor_files(self):
        self.write("tracked.md", "AMBERISH\n")
        self.stage()
        self.write("new.md", "amber\n")
        self.write("ignored/x.md", "amber\n")
        self.write("plugins/extern/vendor.md", "amber\n")
        self.write("binary.bin", b"\0amber")
        self.write("wide.md", "amber".encode("utf-16"))
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("3 local wording findings", result.stdout)
        self.assertNotIn("ignored/x", result.stdout)
        self.assertNotIn("vendor.md", result.stdout)

    def test_missing_local_configuration_skips_only_wording(self):
        (self.root / "tools/local.toml").unlink()
        self.write("new.md", "amber\n")
        self.assertEqual(self.check().returncode, 0)
        self.write("new.md", "disk " + "Q:" + "/private/file\n")
        self.assertEqual(self.check().returncode, 1)

    def test_invalid_rule_fails_closed(self):
        self.write("tools/local.toml", '[wording]\navoid = [{pattern="amber"}]\n')
        self.assertEqual(self.check().returncode, 1)

    def test_path_exemptions_do_not_exempt_local_wording(self):
        self.write("README.md", "amber\n" + "Q:" + "/example\n")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("0 workstation paths; 1 local wording findings", result.stdout)

    def test_index_ignores_unstaged_repairs_and_unstaged_bad_text(self):
        self.write("tracked.md", "amber\n")
        self.stage()
        self.write("tracked.md", "approved\n")
        self.assertEqual(self.check("--index").returncode, 1)
        self.stage()
        self.write("tracked.md", "amber\n")
        self.assertEqual(self.check("--index").returncode, 0)

    def test_private_index_controls_both_hook_checks(self):
        self.ledger()
        self.stage()
        private = self.root / "private.index"
        shutil.copyfile(self.root / ".git/index", private)
        env = {**self.env, "GIT_INDEX_FILE": str(private)}
        self.write("tracked.md", "amber\n")
        self.stage()
        result = self.hook(env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.hook()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.write("tracked.md", "approved\n")
        self.ledger("missing.py")
        self.stage()
        self.ledger()
        result = self.hook()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing repo file missing.py", result.stderr)
        self.assertEqual(self.hook(env).returncode, 0)

    def test_staged_deletion_is_not_replaced_by_an_untracked_worktree_file(self):
        self.ledger()
        self.stage()
        self.git("rm", "--cached", "patch.py")
        result = self.hook()
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing repo file patch.py", result.stderr)

    def test_message_uses_both_local_tables_without_scanning_the_worktree(self):
        self.write("tools/local.toml", '[wording]\navoid = [{pattern="amber*", reason="Use approved color."}]\n'
                   '[commit_wording]\navoid = [{pattern="violet", reason="Describe the change."}]\n')
        self.write("message.txt", "An amberish change\n")
        self.assertEqual(self.check("--message", "message.txt").returncode, 1)
        self.write("message.txt", "A VIOLET wrote this\n")
        self.assertEqual(self.check("--message", "message.txt").returncode, 1)
        self.write("message.txt", "Update VIOLET.md and src/violet.py; leave ultraviolet unchanged.\n")
        self.write("unstaged.md", "amber\n")
        self.assertEqual(self.check("--message", "message.txt").returncode, 0)
        self.write("message.txt", "violet.\n")
        self.assertEqual(self.check("--message", "message.txt").returncode, 1)
        (self.root / "tools/local.toml").unlink()
        self.assertEqual(self.check("--message", "message.txt").returncode, 0)

    def test_message_hook_receives_the_actual_message_filename(self):
        self.write("tools/hooks/commit-msg", (ROOT / "tools/hooks/commit-msg").read_bytes())
        self.git("config", "core.hooksPath", "tools/hooks")
        self.write("message with spaces.txt", "amber\n")
        result = subprocess.run(["git", "hook", "run", "commit-msg", "--", "message with spaces.txt"],
                                cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("1 local wording findings", result.stdout + result.stderr)
        self.write("message with spaces.txt", "Approved wording\n")
        result = subprocess.run(["git", "hook", "run", "commit-msg", "--", "message with spaces.txt"],
                                cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
