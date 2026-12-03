"""Executable argument fixtures from the reference MO2 INI."""

import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import install_tools


class ExecutableTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.instance = Path(temporary.name)
        self.path = self.instance / "ModOrganizer.ini"
        self.backup = self.instance / "backup"
        self.backup.mkdir()
        self.enterContext(patch.object(install_tools, "MO2", self.instance))
        self.enterContext(patch.object(install_tools, "GAME", self.instance / "Stock Game"))
        self.processes = self.enterContext(patch.object(install_tools, "instance_processes", return_value=[]))

    def write(self, entries):
        install_tools.update_executables(entries, self.backup, False)

    def test_reference_arguments_round_trip_exactly(self):
        mo2 = (install_tools.ROOT / "MO2").as_posix()
        windows = mo2.replace("/", "\\")
        # These are the nonempty reference arguments, plus its empty value.
        fixtures = [
            ("", ""),
            ("-IKnowWhatImDoing -sse", "-IKnowWhatImDoing -sse"),
            ("-IKnowWhatImDoing -sse -quickautoclean", "-IKnowWhatImDoing -sse -quickautoclean"),
            ("-IKnowWhatImDoing -sse -veryquickshowconflicts", "-IKnowWhatImDoing -sse -veryquickshowconflicts"),
            (r'"--appmode=\"edit\""', '--appmode="edit"'),
            ("-SSE", "-SSE"),
            ("-SSE -memory", "-SSE -memory"),
            (rf'--tesv \"{mo2}/Stock Game\" --output \"{mo2}/mods/Elder Souls - Pandora Output\" --auto_run --auto_close',
             f'--tesv "{mo2}/Stock Game" --output "{mo2}/mods/Elder Souls - Pandora Output" --auto_run --auto_close'),
            ('\\"' + (windows + r'\Stock Game\data').replace('\\', '\\\\') + '\\"',
             '"' + windows + r'\Stock Game\data"'),
        ]
        self.path.write_bytes(b"[customExecutables]\r\nsize=0\r\n")
        entries = [{"title": f"Tool {index}", "arguments": decoded}
                   for index, (_, decoded) in enumerate(fixtures, 1)]
        self.write(entries)
        written = self.path.read_bytes()
        for index, (encoded, decoded) in enumerate(fixtures, 1):
            with self.subTest(index=index):
                self.assertIn(f"{index}\\arguments = {encoded}\r\n".encode(), written)
                self.assertEqual(install_tools.qsettings_decode(encoded), decoded)
        self.write(entries)
        self.assertEqual(self.path.read_bytes(), written)

    def test_manifest_pandora_is_encoded_once_and_reruns_are_unchanged(self):
        entries = tomllib.loads(install_tools.MANIFEST.read_text(encoding="utf-8"))["executable"]
        pandora = next(entry for entry in entries if entry["title"] == "Pandora")
        self.path.write_bytes(b'[customExecutables]\r\nsize=1\r\n1\\title=Pandora\r\n1\\arguments=\r\n')
        self.write([pandora])
        written = self.path.read_bytes()
        expected = (rf'1\arguments=--tesv \"{self.instance.as_posix()}/Stock Game\" '
                    rf'--output \"{self.instance.as_posix()}/mods/Elder Souls - Pandora Output\" --auto_run --auto_close')
        self.assertIn(expected.encode() + b"\r\n", written)
        self.assertNotIn(b'\\\\\\"', written)
        self.write([pandora])
        self.assertEqual(self.path.read_bytes(), written)

    def test_existing_qsettings_values_keep_original_spelling(self):
        original = b'[customExecutables]\r\nsize=1\r\n1\\title="Tool"\r\n1\\arguments="--appmode=\\"edit\\""\r\n'
        self.path.write_bytes(original)
        self.write([{"title": "Tool", "arguments": '--appmode="edit"'}])
        self.assertEqual(self.path.read_bytes(), original)

    def test_scalar_escapes_preserve_argument_values(self):
        for value in [' leading;comma,equals=trailing ', '@literal', 'line\nwith\ttabs\t', '\0face', '\x01abc', r'"folder\file"']:
            with self.subTest(value=value):
                self.assertEqual(install_tools.qsettings_decode(install_tools.qsettings_encode(value)), value)

    def test_running_instance_is_not_modified(self):
        original = b'[customExecutables]\nsize=0\n'
        self.path.write_bytes(original)
        self.processes.return_value = [{"Name": "ModOrganizer.exe"}]
        with self.assertRaises(SystemExit):
            self.write([{"title": "Pandora", "arguments": '--auto_run --auto_close'}])
        self.assertEqual(self.path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
