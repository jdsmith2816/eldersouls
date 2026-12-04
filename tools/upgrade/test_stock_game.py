"""Small fixture tests for the Stock Game assembly command."""

import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import stock_game
from wjlib import wj_hash_bytes, wj_hash_file


def octodelta(*commands) -> bytes:
    """An Octodiff delta: ("copy", start, length) reads the basis, ("data", bytes) inserts bytes."""
    out = b"OCTODELTA\x01\x04SHA1" + struct.pack("<i", 20) + bytes(20) + b">>>"
    for command in commands:
        if command[0] == "copy":
            out += b"\x60" + struct.pack("<qq", command[1], command[2])
        else:
            out += b"\x80" + struct.pack("<q", len(command[1])) + command[1]
    return out


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.instance = self.root / "instance"
        self.game = self.instance / "Stock Game"
        self.stock = self.root / "stock"
        self.cleaned = self.root / "cleaned"
        self.payload = self.root / "payload"
        self.archive = self.root / "list.wabbajack"
        for rel in ("SkyrimSE.exe", "Data/Skyrim.esm", "bink2w64.dll", "Data/Video/BGS_Logo.bik"):
            self.put(self.stock / rel, "vanilla " + rel)
        for rel in ("CreationKit.exe", "Data/Source/Scripts/foo.psc", "Skyrim.ccc", "Data/ccExample.esm"):
            self.put(self.stock / rel, "not game content")
        for rel in stock_game.CLEANED_MASTERS:
            self.put(self.cleaned / Path(rel).name, "cleaned " + rel)
        for rel in ("enbseries.ini", "skse64_loader.exe", "tbb.dll", "Data/from-game.esm"):
            self.put(self.game / rel, "old " + rel)
        self.put(self.game / "enbseries/_weatherlist.ini", "1.5.3 weathers")
        self.put(self.game / "junk.xxHash", "junk")
        self.downloads = self.root / "downloads"
        self.downloads.mkdir()
        self.preset = self.downloads / "preset.zip"
        with zipfile.ZipFile(self.preset, "w") as preset:
            preset.writestr("Preset/enbseries.ini", "old enbseries")
            preset.writestr("Preset/enbseries/_weatherlist.ini", "1.5.3 weathers")
        preset_hash = wj_hash_file(self.preset)
        self.editor = (
            "CreationKit.exe", "CreationKit.ini", "CreationKitCustom.ini", "CreationKit/Editor.dll",
            "CK64Fixes/CK64Fixes.ini", "CK64Fixes.dll", "CKPE/patch.dll", "CKPE.ini",
            "WINHTTP.dll", "vmm-x64.dll", "skyrim64_test.ini", "Data/CreationKit - Textures.bsa",
        )
        for rel in self.editor:
            self.put(self.stock / rel, "Steam editor payload")
            self.put(self.game / rel, "list-owned editor payload")
        self.put(self.payload / "skse64_loader.exe", "new loader")
        self.put(self.payload / "skse64_1_6_1170.dll", "new DLL")
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("modlist", json.dumps({
                "Archives": [{"Hash": "game", "State": {"$type": "GameFileSourceDownloader, Wabbajack.Lib"}},
                             {"Hash": preset_hash, "Name": "preset.zip", "State": {"$type": "NexusDownloader"}}],
                "Directives": [
                    {"$type": "PatchedFromArchive", "To": "Game Folder Files\\enbseries.ini",
                     "Hash": wj_hash_bytes(b"old enbseries.ini"), "PatchID": "patch",
                     "ArchiveHashPath": [preset_hash, "Preset\\enbseries.ini"]},
                    {"$type": "FromArchive", "To": "Game Folder Files\\enbseries\\_weatherlist.ini",
                     "Hash": wj_hash_bytes(b"1.5.3 weathers"),
                     "ArchiveHashPath": [preset_hash, "Preset\\enbseries\\_weatherlist.ini"]},
                    {"To": "Stock Game\\skse64_loader.exe", "ArchiveHashPath": ["mod"]},
                    {"To": "Stock Game\\tbb.dll", "ArchiveHashPath": ["mod"]},
                    {"To": "Stock Game\\Data\\from-game.esm", "ArchiveHashPath": ["game"]},
                    *({"To": "Game Folder Files/" + rel, "ArchiveHashPath": ["editor"]}
                      for rel in self.editor),
                ],
            }))
            archive.writestr("patch", octodelta(("copy", 0, 13), ("data", b".ini")))
        self.manifest = {"root": [{"source": str(self.payload), "files": {
            "skse64_loader.exe": "", "skse64_1_6_1170.dll": "",
        }, "remove": ["tbb.dll"]}]}
        self.enterContext(patch.object(stock_game, "MO2", self.instance))
        self.enterContext(patch.object(stock_game, "DOWNLOADS", self.root / "no-downloads"))
        self.running = self.enterContext(patch.object(stock_game, "instance_processes", return_value=[]))
        self.enterContext(patch.object(stock_game.upgrade, "load_manifest", return_value=self.manifest))
        self.pinned = "old enbseries.ini\n\n[SNOW]\nEnable=false"
        self.enterContext(patch.object(stock_game, "ENB_PINS", {"enbseries.ini": stock_game.PinnedFile(
            wj_hash_bytes(self.pinned.encode()), (("SNOW", "Enable", "fixture"),))}))

    @staticmethod
    def put(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_assembly_replaces_runtime_preserves_extras_and_drops_unowned_files(self):
        report = self.root / "report.json"
        stock_game.assemble(self.stock, self.cleaned, self.archive, report)
        self.assertEqual({p.relative_to(self.game).as_posix() for p in self.game.rglob("*") if p.is_file()}, {
            "SkyrimSE.exe", "Data/Skyrim.esm", "bink2w64.dll", "Data/Video/BGS_Logo.bik",
            "enbseries.ini", "enbseries/_weatherlist.ini", "skse64_loader.exe", "skse64_1_6_1170.dll",
        })
        self.assertEqual((self.game / "SkyrimSE.exe").read_text(), "vanilla SkyrimSE.exe")
        self.assertEqual((self.game / "enbseries.ini").read_text(), self.pinned)
        self.assertEqual((self.game / "skse64_loader.exe").read_text(), "new loader")
        for rel in stock_game.CLEANED_MASTERS:
            self.assertEqual((self.instance / "mods/Cleaned Vanilla ESMs" / Path(rel).name).read_text(), "cleaned " + rel)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.instance.rglob("*") if p.is_file()}
        stock_game.assemble(self.stock, self.cleaned, self.archive, report)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.instance.rglob("*") if p.is_file()})
        result = json.loads(report.read_text())
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["removed"], [])
        self.assertEqual(result["cleaned_changed"], [])
        self.assertEqual(result["restored_1_5_3"], [])

    def test_drifted_extras_are_rebuilt_from_the_original_archive_and_patch(self):
        if not stock_game.SEVENZIP or not stock_game.SEVENZIP.is_file():
            self.skipTest("Configured Wabbajack 7-Zip extractor is unavailable")
        self.put(self.game / "enbseries.ini", "old enbseries.ini\n[ADDED]\nKey=1")
        (self.game / "enbseries/_weatherlist.ini").unlink()
        report = self.root / "report.json"
        with patch.object(stock_game, "DOWNLOADS", self.downloads):
            stock_game.assemble(self.stock, self.cleaned, self.archive, report)
            self.assertEqual((self.game / "enbseries.ini").read_text(), self.pinned)
            self.assertEqual((self.game / "enbseries/_weatherlist.ini").read_text(), "1.5.3 weathers")
            self.assertEqual(json.loads(report.read_text())["restored_1_5_3"],
                             ["enbseries.ini", "enbseries/_weatherlist.ini"])
            stock_game.assemble(self.stock, self.cleaned, self.archive, report)
        result = json.loads(report.read_text())
        self.assertEqual((result["changed"], result["restored_1_5_3"]), ([], []))

    def test_drifted_extra_with_changed_archive_fails_before_mutation(self):
        self.put(self.game / "enbseries.ini", "runtime save")
        with zipfile.ZipFile(self.preset, "a") as preset:
            preset.writestr("other.txt", "changes the archive hash")
        with patch.object(stock_game, "DOWNLOADS", self.downloads), self.assertRaises(SystemExit):
            stock_game.assemble(self.stock, self.cleaned, self.archive, None)
        self.assertEqual((self.game / "enbseries.ini").read_text(), "runtime save")
        self.assertFalse((self.game / "SkyrimSE.exe").exists())

    def test_pinned_file_with_unexpected_hash_fails_before_mutation(self):
        self.enterContext(patch.object(stock_game, "ENB_PINS", {"enbseries.ini": stock_game.PinnedFile(
            wj_hash_bytes(b"other"), (("SNOW", "Enable", "fixture"),))}))
        with self.assertRaises(SystemExit):
            stock_game.assemble(self.stock, self.cleaned, self.archive, None)
        self.assertEqual((self.game / "enbseries.ini").read_text(), "old enbseries.ini")
        self.assertFalse((self.game / "SkyrimSE.exe").exists())

    def test_pin_ini_writes_keys_off_in_their_sections(self):
        data = b"[EFFECT]\r\nEnableSnow=true\r\nEnableTerrainBlending=true\r\n\r\n[WATER]\r\nEnable=true"
        pins = [("EFFECT", "EnableTerrainBlending"), ("effect", "EnableDynamicCubemap"), ("SNOW", "Enable")]
        pinned = stock_game.pin_ini(data, pins)
        self.assertEqual(pinned, b"[EFFECT]\r\nEnableSnow=true\r\nEnableTerrainBlending=false\r\n"
                                 b"EnableDynamicCubemap=false\r\n\r\n[WATER]\r\nEnable=true\r\n\r\n[SNOW]\r\nEnable=false")
        self.assertEqual(stock_game.pin_ini(pinned, pins), pinned)

    def test_list_owned_editor_payload_is_excluded_even_when_missing(self):
        (self.game / "WINHTTP.dll").unlink()
        report = self.root / "report.json"
        stock_game.assemble(self.stock, self.cleaned, self.archive, report)
        for rel in self.editor:
            self.assertFalse((self.game / rel).exists(), rel)
        result = json.loads(report.read_text())
        self.assertEqual(set(result["excluded_editor"]), set(self.editor))
        self.assertFalse(set(result["kept"]) & set(self.editor))

    def test_running_instance_is_untouched(self):
        self.running.return_value = [{"Name": "ModOrganizer.exe", "ProcessId": 1, "ExecutablePath": None}]
        with self.assertRaises(SystemExit):
            stock_game.assemble(self.stock, self.cleaned, self.archive, None)
        self.assertEqual((self.game / "skse64_loader.exe").read_text(), "old skse64_loader.exe")
        self.assertFalse((self.game / "SkyrimSE.exe").exists())

    def test_missing_extra_fails_before_mutation(self):
        (self.game / "enbseries.ini").unlink()
        with self.assertRaises(SystemExit):
            stock_game.assemble(self.stock, self.cleaned, self.archive, None)
        self.assertEqual((self.game / "skse64_loader.exe").read_text(), "old skse64_loader.exe")
        self.assertFalse((self.game / "SkyrimSE.exe").exists())


if __name__ == "__main__":
    unittest.main()
