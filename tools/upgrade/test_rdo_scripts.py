"""RDO's missing-script selection adds files without replacing installed mod files."""
import hashlib
import io
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import apply as upgrade


NAME = "Elder Souls - RDO Missing Scripts"
SCRIPTS = {
    "inviseyesfix", "rdo_calmactorseffect", "rdo_defaultidlecommenttimer",
    "rdo_ffriftengrelkaqitemaliasscript", "rdo_giveplayerpotionitemtif",
    "rdo_hirelingcommentfdelf", "rdo_hirelingcommentfnord",
    "rdo_hirelingcommentmbrute", "rdo_hirelingcommentmdelf",
    "rdo_hirelingcommentmdelfcy", "rdo_hirelingcommentmevnt",
    "rdo_hirelingcommentmnord", "rdo_hirelingcommentmye",
    "rdo_marriageaskagree", "rdo_marriageweddinghousechoice",
    "rdo_nextidlecommentmcnd", "rdo_ownquestsetstage10",
    "rdo_ownquestsetstage200", "rdo_ownquestsetstage40", "rdo_spousegivegold",
}


class RdoScriptInstallTests(unittest.TestCase):
    def entry(self):
        return next(row for row in upgrade.load_manifest()["mod"] if row["name"] == NAME)

    def archive(self, directory):
        archive = directory / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as output:
            for name in SCRIPTS:
                output.writestr(f"scripts/{name}.pex", name.encode())
            output.writestr("scripts/rdo_mcmconfig.pex", b"must not replace the existing script")
            output.writestr("scripts/rdo_ownquestsetstage20.pex", b"unapproved binding")
            output.writestr("scripts/eyesfix.pex", b"separate unapproved fix")
            output.writestr("RDO Updated.esp", b"must not add a plugin")
        return archive

    def test_manifest_pins_only_the_approved_absent_scripts(self):
        entry = self.entry()
        self.assertEqual(entry["nexus"], {
            "mod": 44601, "file": 810215,
            "sha256": "288e42627ba1e8024791de20bb35fd9fbf300a07a588c59cc4167d33b1d2e688",
        })
        self.assertEqual(entry["files"], {f"scripts/{name}.pex": "scripts" for name in SCRIPTS})
        self.assertEqual(entry["above"], "Relationship Dialogue Overhaul - MCM")
        self.assertNotIn("replaces", entry)

    def test_apply_leaves_every_existing_mod_file_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = Path(directory)
            mods = instance / "mods"
            old = mods / "Relationship Dialogue Overhaul - MCM"
            (old / "scripts").mkdir(parents=True)
            (old / "scripts/rdo_mcmconfig.pex").write_bytes(b"installed MCM script")
            (old / "Relationship Dialogue Overhaul.esp").write_bytes(b"installed plugin")
            (old / "meta.ini").write_bytes(b"installed metadata")
            before = {path: path.read_bytes() for path in mods.rglob("*") if path.is_file()}
            archive = self.archive(instance)
            entry = self.entry()
            entry["nexus"] = {**entry["nexus"], "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}
            with patch.object(upgrade, "MO2", instance), patch.object(upgrade, "find_archive", return_value=archive), redirect_stdout(io.StringIO()):
                upgrade.install(entry, False)
                installed = {path.relative_to(mods / NAME).as_posix(): path.read_bytes()
                             for path in (mods / NAME).rglob("*") if path.is_file()}
                upgrade.install(entry, False)
            self.assertEqual({path: path.read_bytes() for path in before}, before)
            self.assertEqual(set(installed), {f"scripts/{name}.pex" for name in SCRIPTS} | {"meta.ini"})
            self.assertEqual({path.relative_to(mods / NAME).as_posix(): path.read_bytes()
                              for path in (mods / NAME).rglob("*") if path.is_file()}, installed)
            for name in SCRIPTS:
                self.assertEqual(installed[f"scripts/{name}.pex"], name.encode())

    def test_archive_mismatch_stops_before_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = Path(directory)
            (instance / "mods").mkdir()
            archive = self.archive(instance)
            entry = self.entry()
            with patch.object(upgrade, "MO2", instance), patch.object(upgrade, "find_archive", return_value=archive):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    upgrade.install(entry, False)
            self.assertFalse((instance / "mods" / NAME).exists())


if __name__ == "__main__":
    unittest.main()
