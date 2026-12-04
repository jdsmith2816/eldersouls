"""Fix-ledger validation and MO2 notes preservation fixtures."""
from copy import deepcopy
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import fixes
from install_tools import qsettings_decode, qsettings_encode


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "patch.py").write_text("pass\n", encoding="utf-8")
        self.row = dict(id="example-fix", mod="Example", nexus={"mod": 1, "file": 2}, version="1.0",
                        affected=["Scripts/example.pex"], problem="Wrong event name.", symptom="The event never runs.",
                        fix="Use the engine event name.", apply="Run patch.py.", classification="pre-existing bug",
                        status="applied", recheck="Diff the event name upstream; remove the patch if corrected.",
                        repo_paths=["patch.py"], evidence=["patch.py", "https://example.com/issue/1"])

    def data(self):
        return {"schema_version": 1, "fix": [deepcopy(self.row)]}

    def test_valid_schema_and_existing_paths(self):
        self.assertEqual(fixes.validate(self.data(), self.root), [])

    def test_rejects_missing_paths_including_evidence(self):
        for field in ("repo_paths", "evidence"):
            data = self.data()
            data["fix"][0][field] = ["missing.py"]
            self.assertTrue(any("missing repo file" in e for e in fixes.validate(data, self.root)))

    def test_rejects_missing_or_wrong_field_types(self):
        for field in fixes.TEXT_FIELDS + fixes.LIST_FIELDS + ("nexus",):
            data = self.data()
            del data["fix"][0][field]
            self.assertTrue(fixes.validate(data, self.root), field)
        for field, value in (("nexus", {"mod": True, "file": 2}), ("affected", "file"),
                             ("classification", "bug"), ("classification", []), ("status", []),
                             ("status", "done"), ("mod", "../Example")):
            data = self.data()
            data["fix"][0][field] = value
            self.assertTrue(fixes.validate(data, self.root), field)

    def test_rejects_duplicate_ids_unsafe_paths_and_bad_schema(self):
        data = self.data()
        data["fix"].append(deepcopy(self.row))
        self.assertTrue(any("duplicate id" in e for e in fixes.validate(data, self.root)))
        for path in ("../patch.py", "/patch.py", "folder\\patch.py"):
            data = self.data()
            data["fix"][0]["repo_paths"] = [path]
            self.assertTrue(any("unsafe repo path" in e for e in fixes.validate(data, self.root)))
        self.assertTrue(fixes.validate({"schema_version": 2, "fix": []}, self.root))
        self.assertTrue(fixes.validate({"schema_version": 1, "fix": [False]}, self.root))

    def test_non_nexus_source_requires_reason(self):
        data = self.data()
        data["fix"][0]["nexus"] = {"mod": 0, "file": 0}
        self.assertTrue(fixes.validate(data, self.root))
        data["fix"][0]["nexus_reason"] = "List-owned generated integration; not a Nexus download."
        self.assertEqual(fixes.validate(data, self.root), [])

    def test_command_returns_nonzero_for_invalid_toml_or_schema(self):
        ledger = self.root / "invalid.toml"
        for text in ("[", "schema_version=1\n"):
            ledger.write_text(text, encoding="utf-8")
            with patch("sys.stderr"):
                self.assertEqual(fixes.main(["check", "--ledger", str(ledger)]), 1)

    def test_repository_ledger(self):
        data = tomllib.loads(fixes.LEDGER.read_text(encoding="utf-8"))
        self.assertEqual(fixes.validate(data), [])

    def test_report_groups_fixes_under_original_mod(self):
        rows = [self.row, {**self.row, "id": "second-fix", "status": "pending"}]
        report = fixes.report(rows)
        self.assertEqual(report.count("## Example (2)"), 1)
        self.assertIn("second-fix [pending]", report)
        self.assertIn(self.row["recheck"], report)


class NotesTests(unittest.TestCase):
    def test_replace_only_owned_block_preserves_surrounding_notes(self):
        old = fixes.START + "\nOld fix\n" + fixes.END
        new = fixes.START + "\nNew fix\n" + fixes.END
        before = "Curator's prefix\n\n" + old + "\nSuffix with \\paths and 100%"
        expected = "Curator's prefix\n\n" + new + "\nSuffix with \\paths and 100%"
        self.assertEqual(fixes.replace_block(before, new), expected)
        self.assertEqual(fixes.replace_block(expected, new), expected)

    def test_appending_block_is_idempotent(self):
        block = fixes.START + "\nNew fix\n" + fixes.END
        for original in ("", "Curator note", "Curator note\n"):
            once = fixes.replace_block(original, block)
            self.assertTrue(once.startswith(original))
            self.assertEqual(fixes.replace_block(once, block), once)

    def test_refuses_malformed_or_duplicate_blocks(self):
        block = fixes.START + "\nFix\n" + fixes.END
        for notes in (fixes.START, fixes.END, block + "\n" + block):
            with self.assertRaises(ValueError):
                fixes.replace_block(notes, block)

    def test_meta_preserves_other_bytes_encoding_newlines_and_notes(self):
        block = fixes.START + "\nFix with comma, quote \" and \\path\n" + fixes.END
        old_notes = 'Curator note, "quoted"\n' + r'folder\file'
        for encoding in ("utf-8", "utf-8-sig", "utf-16"):
            original = ('[General]\r\nmodid=123\r\nnotes=' + qsettings_encode(old_notes) + '\r\nversion=1\r\n[installedFiles]\r\nsize=1\r\n').encode(encoding)
            updated = fixes.update_meta(original, block)
            text = updated.decode(encoding)
            self.assertIn("modid=123\r\n", text)
            self.assertIn("\r\nversion=1\r\n[installedFiles]\r\nsize=1\r\n", text)
            notes = next(line.split("=", 1)[1] for line in text.splitlines() if line.startswith("notes="))
            self.assertEqual(qsettings_decode(notes), old_notes + "\n\n" + block)
            self.assertEqual(fixes.update_meta(updated, block), updated)

    def test_missing_notes_key_and_duplicate_keys(self):
        block = fixes.START + "\nFix\n" + fixes.END
        for text in ("[General]\nmodid=1\n[Other]\nnotes=unrelated\n", "[General]"):
            updated = fixes.update_meta(text.encode(), block)
            self.assertEqual(fixes.update_meta(updated, block), updated)
            self.assertIn(b"notes=", updated)
        with self.assertRaises(ValueError):
            fixes.update_meta(b"[General]\nnotes=one\nnotes=two\n", block)

    def test_running_instance_never_writes(self):
        with tempfile.TemporaryDirectory() as temporary:
            instance = Path(temporary)
            meta = instance / "mods/Example/meta.ini"
            meta.parent.mkdir(parents=True)
            meta.write_bytes(b"[General]\nnotes=curator\n")
            with patch.object(fixes, "instance_processes", return_value=[{"Name": "ModOrganizer.exe"}]):
                with self.assertRaises(ValueError):
                    fixes.write_notes([{"mod": "Example"}], instance)
            self.assertEqual(meta.read_bytes(), b"[General]\nnotes=curator\n")


    def test_writer_creates_missing_metadata_only_for_existing_mod(self):
        with tempfile.TemporaryDirectory() as temporary:
            instance = Path(temporary)
            mod = instance / "mods/Example"
            mod.mkdir(parents=True)
            row = dict(mod="Example", id="example", status="pending", classification="polish",
                       version="1", fix="Fix.", apply="Pending.", recheck="Diff upstream.")
            with patch.object(fixes, "instance_processes", return_value=[]):
                self.assertEqual(fixes.write_notes([row], instance), 1)
                written = (mod / "meta.ini").read_bytes()
                self.assertEqual(fixes.write_notes([row], instance), 0)
                self.assertEqual((mod / "meta.ini").read_bytes(), written)
                with self.assertRaises(ValueError):
                    fixes.write_notes([{**row, "mod": "Missing"}], instance)
            self.assertFalse((instance / "mods/Missing").exists())

if __name__ == "__main__":
    unittest.main()
