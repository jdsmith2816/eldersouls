"""The targeted-cache installer only touches temporary synthetic CGIDs."""
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lod_grass as grass


class TargetedGrassTests(unittest.TestCase):
    def test_replacement_preserves_tamriel_and_updates_only_the_approved_pins(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            mo2, state = root / "MO2", root / "state"
            cache = mo2 / "mods" / grass.CACHE_MOD / "Grass"
            output = mo2 / "overwrite/Grass"
            profile = mo2 / "profiles" / grass.chain.PROFILE
            for folder in (cache, output, profile, state):
                folder.mkdir(parents=True)
            for name in grass.chain.FILES:
                (profile / name).write_text("# fixture\n")
            names = [name + "x0000y0000.cgid" for name in grass.WORLDS]
            for name in names:
                (cache / name).write_bytes(b"old")
                (output / name).write_bytes(b"new")
            (cache / "Tamrielx0000y0000.cgid").write_bytes(b"retained Tamriel")
            receipt = {"grass": grass.hashes(cache)}
            grass.chain.save(state / "grass-prepared.json", {"profile": grass.chain.generation_inputs(profile),
                "at": datetime.now().isoformat(), "enb_sha256": None})
            log = root / "NGIO-NG.log"
            log.write_text("NGIO-NG v2-3-1-0\n" + "\n".join(
                f"Generating grass for {name}(0, 0)" for name in grass.WORLDS) + "\nGrass generation finished successfully!\n")
            with patch.multiple(grass.chain, MO2=mo2, GAME=root / "Game", STATE=state), patch.object(
                    grass.chain, "closed"), patch.object(grass.chain, "run_receipt", return_value=receipt), patch.object(grass, "restore"):
                grass.install(log)
            self.assertEqual((cache / "Tamrielx0000y0000.cgid").read_bytes(), b"retained Tamriel")
            for name in names:
                self.assertEqual((cache / name).read_bytes(), b"new")
                self.assertEqual((state / "grass-before" / name).read_bytes(), b"old")
            self.assertFalse(list(output.glob("*.cgid")))
            installed = json.loads((state / "grass-verified.json").read_text())
            self.assertEqual(installed["other_files_unchanged"], 1)
            self.assertEqual(installed["new_files"], 3)
            self.assertEqual(receipt["grass"], grass.hashes(cache))

    def test_world_parser_does_not_confuse_tamriel_with_an_allowed_world(self):
        self.assertEqual(grass.world("arnimaDUPLICATE003x-002y-020.cgid"), "arnimaduplicate003")
        self.assertNotIn(grass.world("Tamrielx0000y0000.cgid"), {name.casefold() for name in grass.WORLDS})
        with self.assertRaises(ValueError):
            grass.world("Tamriel.cgid")


if __name__ == "__main__":
    unittest.main()
