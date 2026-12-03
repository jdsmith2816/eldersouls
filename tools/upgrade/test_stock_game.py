"""Small fixture tests for the Stock Game assembly command."""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import stock_game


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
        self.put(self.game / "junk.xxHash", "junk")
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
                "Archives": [{"Hash": "game", "State": {"$type": "GameFileSourceDownloader, Wabbajack.Lib"}}],
                "Directives": [
                    {"To": "Game Folder Files\\enbseries.ini", "ArchiveHashPath": ["mod"]},
                    {"To": "Stock Game\\skse64_loader.exe", "ArchiveHashPath": ["mod"]},
                    {"To": "Stock Game\\tbb.dll", "ArchiveHashPath": ["mod"]},
                    {"To": "Stock Game\\Data\\from-game.esm", "ArchiveHashPath": ["game"]},
                    *({"To": "Game Folder Files/" + rel, "ArchiveHashPath": ["editor"]}
                      for rel in self.editor),
                ],
            }))
        self.manifest = {"root": [{"source": str(self.payload), "files": {
            "skse64_loader.exe": "", "skse64_1_6_1170.dll": "",
        }, "remove": ["tbb.dll"]}]}
        self.enterContext(patch.object(stock_game, "MO2", self.instance))
        self.running = self.enterContext(patch.object(stock_game, "instance_processes", return_value=[]))
        self.enterContext(patch.object(stock_game.upgrade, "load_manifest", return_value=self.manifest))

    @staticmethod
    def put(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_assembly_replaces_runtime_preserves_extras_and_drops_unowned_files(self):
        report = self.root / "report.json"
        stock_game.assemble(self.stock, self.cleaned, self.archive, report)
        self.assertEqual({p.relative_to(self.game).as_posix() for p in self.game.rglob("*") if p.is_file()}, {
            "SkyrimSE.exe", "Data/Skyrim.esm", "bink2w64.dll", "Data/Video/BGS_Logo.bik",
            "enbseries.ini", "skse64_loader.exe", "skse64_1_6_1170.dll",
        })
        self.assertEqual((self.game / "SkyrimSE.exe").read_text(), "vanilla SkyrimSE.exe")
        self.assertEqual((self.game / "enbseries.ini").read_text(), "old enbseries.ini")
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
