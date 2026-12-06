"""MO2 note mapping, ownership, encoding and closed-instance fixtures."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mod_notes as notes
from install_tools import qsettings_decode, qsettings_encode


class ModNotesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.instance = Path(temp.name)
        self.mods = self.instance / "mods"
        self.mods.mkdir()
        self.row = dict(id="event-fix", mod="Original", affected=["Scripts/event.pex"],
                        problem="Wrong event name.", fix="Rename the event. Install Elder Souls - Event Fix.",
                        apply="Build the script.", recheck="Compare the upstream event.", status="applied")
        self.cache = {self.row["id"]: dict(source_hash=notes.source_hash(self.row),
                                        line="The event never ran; ES corrects its name.")}

    def file(self, mod, relative="meta.ini", text="[General]\n"):
        path = self.mods / mod / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_hash_and_missing_cache(self):
        self.assertEqual(notes.check_cache([self.row], self.cache), [])
        self.assertTrue(notes.check_cache([self.row], {}))
        self.assertTrue(notes.check_cache([{**self.row, "fix": "Changed."}], self.cache))
        self.cache["event-fix"]["line"] = "two\nlines"
        self.assertTrue(notes.check_cache([self.row], self.cache))

    def test_refresh_regenerates_only_changed_entries(self):
        calls = []
        def summarize(prompt):
            calls.append(prompt)
            return "New event note."
        result = notes.refresh_cache([self.row], self.cache, summarize)
        self.assertEqual(result, self.cache)
        self.assertEqual(calls, [])
        changed = {**self.row, "problem": "Another event is wrong."}
        result = notes.refresh_cache([changed], self.cache, summarize)
        self.assertEqual(len(calls), 1)
        self.assertIn(changed["problem"], calls[0])
        self.assertEqual(result[changed["id"]]["source_hash"], notes.source_hash(changed))

    def test_bare_comma_notes_and_qt_paragraph_styles(self):
        comment, block = notes.blocks({self.row["id"]: self.row}, [], self.cache)
        raw = b"[General]\nnotes=Dev only, never ship.\n"
        updated = notes.update_meta(raw, comment, block)
        self.assertIn("Dev only, never ship.", qsettings_decode(
            next(line[6:] for line in updated.decode().splitlines() if line.startswith("notes="))))
        rich = '<html><body><p>Keep &amp; this</p>' + block.replace(
            "<p>", '<p style="margin-top:0px;">') + "</body></html>"
        styled = ("[General]\nnotes=" + qsettings_encode(rich) + "\n").encode()
        replaced = notes.update_meta(styled, comment, block)
        self.assertEqual(notes.update_meta(replaced, comment, block), replaced)
        decoded = qsettings_decode(next(line[6:] for line in replaced.decode().splitlines()
                                       if line.startswith("notes=")))
        self.assertEqual(decoded.count(notes.START), 1)
        self.assertIn("<p>Keep &amp; this</p>", decoded)

    def test_source_repairs_map_through_installed_merge_provenance(self):
        self.file("Original", "optional/source.esp", "source")
        self.file("Monsters Merged", "Monsters Merged.esp", "merged")
        self.file("Monsters Merged", "merge - monsters/merge.json",
                  '{"filename":"Monsters Merged.esp","plugins":[{"filename":"source.esp"}]}')
        groups, _, missing = notes.map_folders([self.row], {}, self.mods)
        self.assertIn("event-fix", groups["Original"])
        self.assertIn("event-fix", groups["Monsters Merged"])
        self.assertEqual(missing, [])

    def test_maps_original_file_providers_carrier_and_overlays(self):
        self.file("Original")
        self.file("Other provider", "Scripts/event.pex", "pex")
        self.file("Elder Souls - Event Fix", "Scripts/event.pex", "fixed")
        manifest = {"mod": [dict(name="Elder Souls - Event Fix", above="Original", why="The event was broken.")]}
        groups, overlays, missing = notes.map_folders([self.row], manifest, self.mods)
        self.assertEqual(set(groups), {"Original", "Other provider", "Elder Souls - Event Fix"})
        self.assertEqual(set(overlays), {"Original", "Elder Souls - Event Fix"})
        self.assertEqual(missing, [])

    def test_missing_mapping_does_not_invent_folders(self):
        groups, overlays, missing = notes.map_folders([self.row], {"mod": [dict(name="Absent", above="Unknown", why="Test")]}, self.mods)
        self.assertEqual(groups, {})
        self.assertEqual(overlays, {})
        self.assertEqual(len(missing), 2)
        self.assertEqual(list(self.mods.iterdir()), [])

    def test_record_and_bare_script_providers(self):
        self.file("Monsters Merged", "Monsters Merged.esp", "esp")
        self.file("Scripts", "scripts/example.pex", "pex")
        row = {**self.row, "mod": "Absent", "fix": "Fix the script.",
               "affected": ["Monsters Merged.esp:012345", "example"]}
        groups, _, _ = notes.map_folders([row], {}, self.mods)
        self.assertEqual(set(groups), {"Monsters Merged", "Scripts"})

    def test_html_qt_and_curator_notes_survive_reruns(self):
        comment, block = notes.blocks({self.row["id"]: self.row}, [], self.cache)
        for encoding in ("utf-8", "utf-8-sig", "utf-16"):
            original = ("[General]\r\ncomments=WABBAJACK_NOMATCH_INCLUDE\r\nnotes=" +
                        qsettings_encode('Curator < & "quote"\nfolder\\file') +
                        "\r\nmodid=42\r\n[Other]\r\nnotes=keep\r\n").encode(encoding)
            updated = notes.update_meta(original, comment, block)
            self.assertEqual(notes.update_meta(updated, comment, block), updated)
            text = updated.decode(encoding)
            self.assertIn("\r\nmodid=42\r\n[Other]\r\nnotes=keep\r\n", text)
            values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
            self.assertIn("WABBAJACK_NOMATCH_INCLUDE", qsettings_decode(values["comments"]))
            note_value = next(line.split("=", 1)[1] for line in text.splitlines() if line.startswith("notes="))
            self.assertIn('Curator &lt; &amp; &quot;quote&quot;<br/>folder\\file', qsettings_decode(note_value))
            self.assertIn("Fix id: event-fix", qsettings_decode(note_value))
            self.assertIn(r"\n", note_value)

    def test_preserves_existing_rich_text_outside_owned_block(self):
        prefix, suffix = '<html><body><p>Curator &amp; note</p>', '</body></html>'
        old = prefix + notes.START + "old" + notes.END + suffix
        new = notes.replace_owned(old, notes.START + "new" + notes.END, notes.START, notes.END)
        self.assertEqual(new, prefix + notes.START + "new" + notes.END + suffix)

    def test_refuses_duplicate_or_malformed_blocks_and_keys(self):
        for value in (notes.START, notes.END, notes.START + notes.END + notes.START + notes.END):
            with self.assertRaises(ValueError):
                notes.replace_owned(value, "new", notes.START, notes.END)
        for raw in (b"[General]\nnotes=one\nnotes=two\n", b"[Other]\n"):
            with self.assertRaises(ValueError):
                notes.update_meta(raw, "comment", "note")

    def test_dry_run_running_refusal_and_atomic_idempotent_sync(self):
        path = self.file("Original")
        original = path.read_bytes()
        with patch.object(notes, "instance_processes", return_value=[{"Name": "ModOrganizer.exe"}]):
            self.assertEqual(notes.sync(self.instance, [self.row], {}, self.cache, True)[0], 1)
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(ValueError):
                notes.sync(self.instance, [self.row], {}, self.cache, False)
        with patch.object(notes, "instance_processes", return_value=[]):
            self.assertEqual(notes.sync(self.instance, [self.row], {}, self.cache, False)[0], 1)
            self.assertEqual(notes.sync(self.instance, [self.row], {}, self.cache, False)[0], 0)
        self.assertEqual(list(path.parent.glob("*.pending")), [])


if __name__ == "__main__":
    unittest.main()
