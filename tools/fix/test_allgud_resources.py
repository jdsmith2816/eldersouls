"""Check AllGUD's physical resource view without upstream mesh fixtures."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from allgud_resources import stage_meshes


class ResourceViewTests(unittest.TestCase):
    def test_loaded_archive_order_and_loose_winners_are_preserved(self):
        payloads = {
            "early.bsa": {"meshes/shared.nif": b"early", "meshes/early.nif": b"only early"},
            "late.bsa": {"meshes/shared.nif": b"late", "meshes/loose.nif": b"archive",
                         "textures/not-a-mesh.dds": b"texture"},
        }
        closed = []

        class Reader:
            def __init__(self, path):
                self.name = path.name
                self.files = payloads[self.name]

            def read(self, name):
                return self.files[name]

            def close(self):
                closed.append(self.name)

        log = "\n".join(f"Background Loader: [{name}] Loading Resources." for name in payloads)
        with tempfile.TemporaryDirectory() as folder, patch("allgud_resources.BsaReader", Reader):
            data = Path(folder)
            (data / "meshes").mkdir()
            (data / "meshes/loose.nif").write_bytes(b"loose winner")
            records = stage_meshes(data, log)
            self.assertEqual((data / "meshes/shared.nif").read_bytes(), b"late")
            self.assertEqual((data / "meshes/early.nif").read_bytes(), b"only early")
            self.assertEqual((data / "meshes/loose.nif").read_bytes(), b"loose winner")
            self.assertFalse((data / "textures").exists())
            self.assertEqual(records[0], {"path": "meshes/shared.nif", "archive": "late.bsa",
                                         "bytes": 4, "sha256": hashlib.sha256(b"late").hexdigest()})
            self.assertEqual(stage_meshes(data, log), [])
        self.assertEqual(closed, ["late.bsa", "early.bsa", "late.bsa", "early.bsa"])

    def test_unloaded_archive_log_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "No loaded BSAs"):
            stage_meshes(Path("unused"), "no resources loaded")

    def test_archive_path_is_rejected_before_opening(self):
        with self.assertRaisesRegex(ValueError, "Expected a BSA filename"):
            stage_meshes(Path("unused"), "Background Loader: [../bad.bsa] Loading Resources.")

    def test_mesh_path_cannot_escape_data(self):
        class Reader:
            files = {"meshes/../../escape.nif": b"bad"}

            def __init__(self, path):
                pass

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as folder, patch("allgud_resources.BsaReader", Reader):
            with self.assertRaisesRegex(ValueError, "Unsafe BSA mesh path"):
                stage_meshes(Path(folder), "Background Loader: [bad.bsa] Loading Resources.")


if __name__ == "__main__":
    unittest.main()
