"""Run with python -m unittest discover -s tools/facegen -p test_loose.py."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import loose


class LooseFaceGenTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.mo2 = self.root / "lanes" / "test"
        self.game = self.mo2 / "Stock Game"
        self.state = self.root / ".scratch" / "facegen"
        self.state.mkdir(parents=True)
        self.relative = "meshes/actors/character/facegendata/facegeom/Skyrim.esm/00000001.nif"
        self.dds = "textures/actors/character/facegendata/facetint/Skyrim.esm/00000001.dds"
        for stem in ["SynthNPCsWithFaces", "FaceGenChildren", "FaceGenAstridEnd"]:
            (self.state / (stem + "-targets.json")).write_text(json.dumps([{"nif": self.relative, "dds": self.dds}]))
        self.sources = [self.mo2 / "mods" / "one" / self.relative,
                        self.mo2 / "mods" / "two" / self.dds,
                        self.game / "Data" / self.relative]
        for index, source in enumerate(self.sources):
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(f"original {index}".encode())
        self.output = self.mo2 / "overwrite" / self.relative
        self.output.parent.mkdir(parents=True)
        self.output.write_bytes(b"generated")
        self.untargeted = self.sources[0].with_name("00000002.nif")
        self.untargeted.write_bytes(b"untargeted")
        self.backup = self.state / "hidden" / "lanes" / "test"
        self.originals = {source: source.read_bytes() for source in self.sources}
        patches = [patch.object(loose, "ROOT", self.root), patch.object(loose, "MO2", self.mo2),
                   patch.object(loose, "GAME", self.game), patch.object(loose, "instance_processes", return_value=[]),
                   patch.object(loose, "tool_processes", return_value=[])]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def run_action(self, action):
        with patch("sys.argv", ["loose.py", action]), contextlib.redirect_stdout(io.StringIO()):
            loose.main()

    def test_hides_all_providers_and_restores_originals_without_touching_output(self):
        self.run_action("hide")
        self.run_action("hide")
        for source, original in self.originals.items():
            self.assertFalse(source.exists())
            self.assertEqual((self.backup / "files" / source.relative_to(self.mo2)).read_bytes(), original)
        self.assertEqual(self.output.read_bytes(), b"generated")
        self.assertEqual(self.untargeted.read_bytes(), b"untargeted")
        self.run_action("restore")
        self.run_action("restore")
        for source, original in self.originals.items():
            self.assertEqual(source.read_bytes(), original)
        self.assertEqual(self.output.read_bytes(), b"generated")
        self.run_action("hide")
        self.run_action("restore")
        self.assertEqual(json.loads((self.backup / "manifest.json").read_text())["status"], "restored")

    def test_restore_refuses_to_overwrite_a_new_source_file(self):
        self.run_action("hide")
        source = self.sources[0]
        source.write_bytes(b"unexpected export")
        with self.assertRaises(SystemExit):
            self.run_action("restore")
        self.assertEqual(source.read_bytes(), b"unexpected export")
        self.assertEqual((self.backup / "files" / source.relative_to(self.mo2)).read_bytes(), self.originals[source])

    def test_restore_refuses_changed_backups_before_moving_any_file(self):
        self.run_action("hide")
        source = self.sources[-1]
        (self.backup / "files" / source.relative_to(self.mo2)).write_bytes(b"changed backup")
        with self.assertRaises(SystemExit):
            self.run_action("restore")
        self.assertTrue(all(not source.exists() for source in self.sources))

    def test_hide_resumes_an_interrupted_move(self):
        self.run_action("hide")
        source = self.sources[0]
        (self.backup / "files" / source.relative_to(self.mo2)).rename(source)
        self.run_action("hide")
        self.assertTrue(all(not source.exists() for source in self.sources))
        self.run_action("restore")
        self.assertTrue(all(source.read_bytes() == original for source, original in self.originals.items()))

    def test_refuses_running_editor_even_without_mo2(self):
        with patch.object(loose, "tool_processes", return_value=[{"Name": "CreationKit.exe"}]):
            with self.assertRaises(SystemExit):
                self.run_action("hide")
        self.assertTrue(all(source.read_bytes() == original for source, original in self.originals.items()))


if __name__ == "__main__":
    unittest.main()
