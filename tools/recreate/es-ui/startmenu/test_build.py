"""Exercise the builder against the locally installed pinned game movie."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import os
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("startmenu_build", HERE / "build.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class StartMenuBuildTest(unittest.TestCase):
    def test_stock_is_identical_with_or_without_no_splash(self):
        archive = builder.BsaReader(builder.MO2 / "Stock Game/Data/Skyrim - Interface.bsa")
        try:
            expected = archive.read("interface/startmenu.swf")
        finally:
            archive.close()
        builder.DEFAULT_OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=builder.DEFAULT_OUTPUT) as directory:
            for no_splash in (False, True):
                output = Path(directory) / str(no_splash)
                audit = builder.build(None, "stock", no_splash, output, None)
                self.assertEqual((output / "interface/startmenu.swf").read_bytes(), expected)
                self.assertEqual(audit["sha256"], builder.SOURCE_SHA256)

    def test_changed_input_is_rejected_without_writing_output(self):
        builder.DEFAULT_OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=builder.DEFAULT_OUTPUT) as directory:
            source = Path(directory) / "changed.swf"
            source.write_bytes(b"changed input")
            output = Path(directory) / "output"
            with self.assertRaises(ValueError):
                builder.build(None, "stock", False, output, source)
            self.assertFalse(output.exists())

    def test_public_output_is_rejected(self):
        with self.assertRaises(ValueError):
            builder.build(None, "stock", False, HERE / "forbidden-output", None)
        self.assertFalse((HERE / "forbidden-output").exists())

    @unittest.skipUnless(os.environ.get("FFDEC"), "Set FFDEC to run the placement rebuild tests")
    def test_placement_preserves_fonts_inputs_and_submenus(self):
        ffdec = Path(os.environ["FFDEC"])
        archive = builder.BsaReader(builder.MO2 / "Stock Game/Data/Skyrim - Interface.bsa")
        try:
            original = archive.read("interface/startmenu.swf")
        finally:
            archive.close()
        original_header, original_tags = builder.movie_parts(original)
        with tempfile.TemporaryDirectory(dir=builder.DEFAULT_OUTPUT) as directory:
            for preset in ("bottom-center", "left-column"):
                outputs = []
                for no_splash in (False, True):
                    target = Path(directory) / (preset + str(no_splash))
                    builder.build(ffdec, preset, no_splash, target, None)
                    outputs.append((target / "interface/startmenu.swf").read_bytes())
                self.assertEqual(outputs[0], outputs[1])
                header, tags = builder.movie_parts(outputs[0])
                self.assertEqual(header, original_header)
                self.assertEqual(len(tags), len(original_tags))
                changed = [a[0] for a, b in zip(original_tags, tags) if a != b]
                self.assertEqual(changed, [12])

    @unittest.skipUnless(os.environ.get("FFDEC"), "Set FFDEC to run the compiled fade tests")
    def test_compiled_gated_fade_and_missing_dll_timeout(self):
        ffdec = Path(os.environ["FFDEC"])
        with tempfile.TemporaryDirectory(dir=builder.DEFAULT_OUTPUT) as directory:
            target = Path(directory)
            for preset, timing, gated, mode in (("bottom-center", (0, 1), True, "ready"),
                                                 ("stock", (0.5, 1), False, "timed")):
                output = target / mode
                builder.build(ffdec, preset, False, output, None, timing, gated, 20)
                exported = output / "export"
                subprocess.run(["java", "-Djna.nosys=true", "-jar", str(ffdec),
                                "-config", "parallelSpeedUp=0", "-onerror", "abort",
                                "-export", "script", str(exported), str(output / "interface/startmenu.swf")],
                               check=True, capture_output=True)
                subprocess.run(["node", str(HERE / "verify_fade.cjs"),
                                str(exported / "scripts/frame_1/DoAction.as"), mode], check=True)

    @unittest.skipUnless(os.environ.get("FFDEC"), "Set FFDEC to run the compiled page layout test")
    def test_compiled_in_place_pages(self):
        ffdec = Path(os.environ["FFDEC"])
        with tempfile.TemporaryDirectory(dir=builder.DEFAULT_OUTPUT) as directory:
            output = Path(directory)
            audit = builder.build(ffdec, "bottom-center", True, output, None,
                                  fade_in=(0, 1), wait_for_ready=True, page_layout="in-place")
            self.assertEqual(audit["pageLayout"], "in-place")
            subprocess.run(["java", "-jar", str(ffdec), "-export", "script", str(output / "export"),
                            str(output / "interface/startmenu.swf")], check=True, capture_output=True)
            subprocess.run(["node", str(HERE / "verify_fade.cjs"),
                            str(output / "export/scripts/frame_1/DoAction.as"), "in-place"], check=True)

    def test_ready_gate_requires_a_fade(self):
        with self.assertRaises(ValueError):
            builder.build(None, "stock", False, builder.DEFAULT_OUTPUT / "invalid", None,
                          wait_for_ready=True)

    def test_relative_output_directory_is_accepted(self):
        with tempfile.TemporaryDirectory(dir=builder.DEFAULT_OUTPUT) as directory:
            relative = (Path(directory) / "output").relative_to(builder.ROOT)
            subprocess.run([sys.executable, str(HERE / "build.py"), "--preset", "stock",
                            "--output", str(relative)], cwd=builder.ROOT, check=True, capture_output=True)
            self.assertTrue((builder.ROOT / relative / "audit.json").is_file())


if __name__ == "__main__":
    unittest.main()
