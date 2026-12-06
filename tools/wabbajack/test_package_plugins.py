"""Check licensed native archives against installed payloads and build outputs."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import package_assets as package
import package_native as native
import package_plugins as plugins


class PluginPackageTests(unittest.TestCase):
    def fixture(self, root, plugin):
        installed = root / "MO2/mods" / plugin.name
        files = {"SKSE/Plugins/" + plugin.dll: b"installed DLL fixture", "retained.ini": b"retained config fixture"}
        for relative, data in files.items():
            destination = installed / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        built = root / "plugins/build" / plugin.target / plugin.dll
        built.parent.mkdir(parents=True)
        built.write_bytes(files["SKSE/Plugins/" + plugin.dll])
        (installed / "meta.ini").write_text("MO2 metadata is not a payload")
        return installed, files

    def test_every_plugin_archive_preserves_installed_bytes_and_stages_valid_meta(self):
        for plugin in plugins.PLUGINS.values():
            with self.subTest(plugin=plugin.target), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                installed, files = self.fixture(root, plugin)
                out = root / "out"
                out.mkdir()
                (root / "LICENSE.md").write_text("MIT fixture")
                common = root / "plugins/extern/CommonLibSSE-NG"
                common.mkdir(parents=True)
                (common / "COPYING.txt").write_text("GPL fixture")
                (common / "EXCEPTIONS.md").write_text("CommonLib exceptions fixture")
                source = out / "SOURCE.zip"
                with zipfile.ZipFile(source, "w") as archive:
                    archive.writestr("COMMIT.txt", "a" * 40)
                common_archive = out / "CommonLib-Source.zip"
                common_archive.write_bytes(b"CommonLib source fixture")
                with patch.object(package, "ROOT", root), patch.object(native, "committed_build", return_value="a" * 40), \
                     patch.object(native, "dependency_notices", return_value=("dependency license fixture", {})), \
                     patch.object(native, "corresponding_source", return_value=(source, common_archive)):
                    result = plugins.pack(root / "MO2", "a" * 40, "test-assets", out, plugin, stage_downloads=True)
                row = result["archives"][0]
                extracted = root / "extracted"
                subprocess.run([str(package.SEVENZIP), "x", "-y", "-o" + str(extracted), str(out / row["file"])],
                               check=True, capture_output=True)
                for relative, expected in files.items():
                    self.assertEqual((extracted / relative).read_bytes(), expected)
                    self.assertEqual((installed / relative).read_bytes(), expected)
                self.assertEqual(set(p.relative_to(installed).as_posix() for p in installed.rglob("*") if p.is_file()),
                                 {*files, "meta.ini"})
                self.assertFalse((extracted / "meta.ini").exists())
                for text in ("MIT fixture", "GPL fixture", "CommonLib exceptions fixture"):
                    self.assertIn(text, (extracted / "LICENSE").read_text())
                self.assertEqual((extracted / "THIRD_PARTY_NOTICES").read_text(), "dependency license fixture")
                with zipfile.ZipFile(extracted / "SOURCE.zip") as archive:
                    self.assertEqual(archive.read("COMMIT.txt"), b"a" * 40)
                staged = root / "MO2/downloads" / row["file"]
                self.assertEqual(package.sha256(staged), row["sha256"])
                self.assertEqual(package.check_meta(staged.with_name(staged.name + ".meta")), ("Http", row["url"]))
                self.assertEqual(result["installed"], {name: hashlib.sha256(data).hexdigest() for name, data in files.items()})

    def test_rejects_changed_or_unexpected_dll_for_every_plugin(self):
        for plugin in plugins.PLUGINS.values():
            with self.subTest(plugin=plugin.target), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                installed, _ = self.fixture(root, plugin)
                extra = installed / "extra.dll"
                extra.write_bytes(b"unexpected")
                with self.assertRaisesRegex(ValueError, "Unexpected native DLL"):
                    plugins.verify_installed(root, root / "MO2", plugin)
                extra.unlink()
                (installed / "SKSE/Plugins" / plugin.dll).write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "differs from its native build"):
                    plugins.verify_installed(root, root / "MO2", plugin)

    def test_rejects_a_payload_change_during_source_packaging(self):
        plugin = plugins.PLUGINS["better-stealing"]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            installed, _ = self.fixture(root, plugin)
            def change_payload(*args):
                (installed / "retained.ini").write_bytes(b"changed during source download")
                return root / "source.zip", root / "common.zip"
            with patch.object(package, "ROOT", root), patch.object(native, "committed_build", return_value="a" * 40), \
                 patch.object(native, "dependency_notices", return_value=("notices", {})), \
                 patch.object(native, "corresponding_source", side_effect=change_payload), \
                 self.assertRaisesRegex(ValueError, "changed while staging"):
                plugins.pack(root / "MO2", "a" * 40, "test-assets", root / "out", plugin)


if __name__ == "__main__":
    unittest.main()
