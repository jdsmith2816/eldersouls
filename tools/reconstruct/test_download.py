"""The download client is importable without machine-local configuration."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class CleanCheckoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = Path(self.temp.name) / "tools" / "reconstruct"
        self.client.mkdir(parents=True)
        for name in ("download.py", "paths.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.client / name)

    def run_client(self, code):
        env = {**os.environ, "PYTHONPATH": str(self.client)}
        return subprocess.run([sys.executable, "-c", code], cwd=self.client,
                              env=env, capture_output=True, text=True)

    def test_import_and_pure_helpers_need_no_local_configuration(self):
        result = self.run_client("import download; print(download.safe('archive:name.zip'))")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "archive_name.zip")

    def test_nexus_authentication_reports_missing_configuration_on_first_use(self):
        result = self.run_client("import download; download.nexus_token()")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Set 'wabbajack'", result.stderr)
        self.assertIn("tools/local.example.toml", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
