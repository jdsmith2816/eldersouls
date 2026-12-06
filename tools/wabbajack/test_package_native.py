"""Check shared source/license payloads and the UI archive that consumes them."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import package_assets as package
import package_death as death
import package_native as native
import package_plugins as plugins
import package_ui as ui


def zipped(files):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as archive:
        for name, data in files.items():
            native.zip_entry(archive, name, data)
    return result.getvalue()


class NativeSourceTests(unittest.TestCase):
    def test_plugins_include_exact_commit_and_hash_checked_dependency_source(self):
        for plugin in (death.NATIVE, ui.NATIVE, *plugins.PLUGINS.values()):
            with self.subTest(plugin=plugin.target), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                out = root / "out"
                out.mkdir()
                build = root / "plugins/build"
                build.mkdir(parents=True)
                (build / "CMakeCache.txt").write_text("SKSE_SUPPORT_PATCH_SAFETY:BOOL=OFF\n")
                own = {f"plugins/{plugin.target}/README.md": b"native source fixture"}
                dependency = b"dependency source fixture"
                evidence = {"packages": {"library": [{"SPDXID": "SPDXRef-resource-1", "downloadLocation": "https://example.invalid/library.tar.gz",
                            "packageFileName": "library.tar.gz", "checksums": [{"algorithm": "SHA512", "checksumValue": hashlib.sha512(dependency).hexdigest()}]}]}}
                def git(folder, *args):
                    if args[0] == "ls-tree" and args[1] != "-r":
                        return b"160000 commit " + b"b" * 40 + b"\tplugins/extern/CommonLibSSE-NG\n"
                    if args[0] == "ls-tree":
                        return b""
                    return zipped(own if folder == root else {"COPYING.txt": b"CommonLib source fixture"})
                class Response:
                    content = dependency
                    def raise_for_status(self):
                        pass
                with patch.object(native, "git", side_effect=git) as calls, patch("requests.get", return_value=Response()):
                    source, common = native.corresponding_source(root, "a" * 40, "test-assets", out, evidence, plugin)
                with zipfile.ZipFile(source) as archive:
                    self.assertEqual(archive.read("COMMIT.txt"), ("a" * 40 + "\n").encode())
                    self.assertEqual(archive.read("third-party/library.tar.gz"), dependency)
                    text = archive.read("README-SOURCE.txt").decode()
                    self.assertIn(plugin.name, text)
                    self.assertIn(package.sha256(common), text)
                    self.assertIn(plugin.build_instructions, text)
                    self.assertEqual(archive.read(next(iter(own))), b"native source fixture")
                self.assertIn(unittest.mock.call(root, "archive", "--format=zip", "a" * 40, *plugin.source_paths), calls.call_args_list)
                evidence["packages"]["library"][0]["checksums"][0]["checksumValue"] = "0" * 128
                with patch.object(native, "git", side_effect=git), patch("requests.get", return_value=Response()), self.assertRaisesRegex(ValueError, "resource hash"):
                    native.corresponding_source(root, "a" * 40, "test-assets", out, evidence, plugin)

    def test_ui_link_evidence_does_not_require_death_diagnostics(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "plugins/build"
            share = build / "vcpkg_installed/x64-windows-static-md/share/spdlog"
            share.mkdir(parents=True)
            (root / "plugins/vcpkg.json").write_text(json.dumps({"dependencies": ["spdlog"]}))
            (share / "copyright").write_text("spdlog fixture license")
            (share / "vcpkg.spdx.json").write_text(json.dumps({"packages": []}))
            (build / "build.ninja").write_text("build elder-souls-ui\\ElderSoulsUI.dll other: LINK input\n  LINK_LIBRARIES = CommonLibSSE.lib\n")
            (build / "CMakeCache.txt").write_text("ES_DEATH_DIAGNOSTICS:BOOL=ON\n")
            common = root / "plugins/extern/CommonLibSSE-NG"
            (common / "extern/openvr").mkdir(parents=True)
            for name in ("COPYING.txt", "EXCEPTIONS.md", "extern/openvr/LICENSE"):
                (common / name).write_text(name)
            tweak = build / "vcpkg_installed/x64-windows-static-md/include/spdlog/tweakme.h"
            tweak.parent.mkdir(parents=True)
            tweak.write_text("#define SPDLOG_USE_STD_FORMAT\n")
            notices, evidence = native.dependency_notices(root, build, ui.NATIVE)
            self.assertIn(ui.NAME, notices)
            self.assertEqual(evidence["target"], "elder-souls-ui")
            spid = plugins.PLUGINS["spell-perk-item-distributor"]
            license_file = root / spid.third_party_licenses[0]
            license_file.parent.mkdir(parents=True)
            license_file.write_text("SPID upstream MIT fixture")
            (build / "build.ninja").write_text(
                "build spell-perk-item-distributor\\po3_SpellPerkItemDistributor.dll other: LINK input\n"
                "  LINK_LIBRARIES = CommonLibSSE.lib\n")
            notices, _ = native.dependency_notices(root, build, spid)
            self.assertIn("SPID upstream MIT fixture", notices)
            spaced = plugins.PLUGINS["zxlice-backstab-parry"]
            (build / "build.ninja").write_text(
                "build zxlice-backstab-parry\\zxlice$ backstab$ and$ parry.dll other: LINK input\n"
                "  LINK_LIBRARIES = CommonLibSSE.lib\n")
            notices, evidence = native.dependency_notices(root, build, spaced)
            self.assertIn(spaced.name, notices)
            self.assertEqual(evidence["target"], "zxlice-backstab-parry")
            (build / "build.ninja").write_text("")
            with self.assertRaisesRegex(ValueError, "UI DLL link inputs"):
                native.dependency_notices(root, build, ui.NATIVE)


class UiPackageTests(unittest.TestCase):
    def fixture(self, root):
        installed = root / "MO2/mods" / ui.NAME
        expected = {}
        for relative, data in {
            "SKSE/Plugins/ElderSoulsUI.dll": b"UI DLL fixture",
            "SKSE/Plugins/ElderSoulsUI.ini": b"[MenuFade]\nMode=auto\n",
            "Elder Souls - UI.esp": b"presentation quest fixture",
            "seq/Elder Souls - UI.seq": b"quest sequence fixture",
            "scripts/ESUI_Player.pex": b"player alias fixture",
            "scripts/source/ESUI_Player.psc": b"authored player source fixture",
            "interface/startmenu.swf": b"vanilla-derived menu fixture",
            "interface/hudmenu.swf": b"third-party-derived menu fixture",
        }.items():
            file = installed / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
            expected[relative] = hashlib.sha256(data).hexdigest()
        audit = root / "tools/recreate/es-ui/dist/build-audit.json"
        audit.parent.mkdir(parents=True)
        audit.write_text(json.dumps({"artifacts": expected}))
        built = root / "plugins/build/elder-souls-ui/ElderSoulsUI.dll"
        built.parent.mkdir(parents=True)
        built.write_bytes((installed / "SKSE/Plugins/ElderSoulsUI.dll").read_bytes())
        return installed

    def test_ui_archive_uses_shared_license_and_source_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            installed = self.fixture(root)
            out = root / "out"
            out.mkdir()
            (root / "LICENSE.md").write_text("MIT fixture")
            common = root / "plugins/extern/CommonLibSSE-NG"
            common.mkdir(parents=True)
            (common / "COPYING.txt").write_text("GPL fixture")
            (common / "EXCEPTIONS.md").write_text("CommonLib exceptions fixture")
            source = out / "SOURCE.zip"
            source.write_bytes(zipped({"COMMIT.txt": b"a" * 40}))
            common_archive = out / "CommonLib-Source.zip"
            common_archive.write_bytes(b"CommonLib source fixture")
            with patch.object(package, "ROOT", root), patch.object(native, "committed_build", return_value="a" * 40) as committed, \
                 patch.object(native, "dependency_notices", return_value=("dependency license fixture", {})), \
                 patch.object(native, "corresponding_source", return_value=(source, common_archive)) as sources:
                result = ui.pack(root / "MO2", "a" * 40, "test-assets", out, package.DEFAULT_BUDGET, False)
            self.assertEqual(committed.call_args.args[2], ui.NATIVE)
            self.assertEqual(sources.call_args.args[-1], ui.NATIVE)
            row = result["archives"][0]
            extracted = root / "extracted"
            subprocess.run([str(package.SEVENZIP), "x", "-y", "-o" + str(extracted), str(out / row["file"])], check=True, capture_output=True)
            self.assertEqual((extracted / "SKSE/Plugins/ElderSoulsUI.dll").read_bytes(), (installed / "SKSE/Plugins/ElderSoulsUI.dll").read_bytes())
            for text in ("MIT fixture", "GPL fixture", "CommonLib exceptions fixture"):
                self.assertIn(text, (extracted / "LICENSE").read_text())
            self.assertEqual((extracted / "THIRD_PARTY_NOTICES").read_text(), "dependency license fixture")
            with zipfile.ZipFile(extracted / "SOURCE.zip") as archive:
                self.assertEqual(archive.read("COMMIT.txt"), b"a" * 40)
            self.assertEqual(package.check_meta(out / (row["file"] + ".meta")), ("Http", row["url"]))
            names = {file["path"] for file in row["files"]}
            self.assertEqual(names, ui.PUBLISHED_FILES | ui.LICENSE_FILES)
            self.assertNotIn("interface/startmenu.swf", names)
            self.assertNotIn("interface/hudmenu.swf", names)
            self.assertEqual(result["patch_from_originals"], ["interface/hudmenu.swf", "interface/startmenu.swf"])
            add_licenses = native.add_license_files
            def inject_derived_movie(staged, *args):
                add_licenses(staged, *args)
                (staged / "interface").mkdir()
                (staged / "interface/hudmenu.swf").write_bytes(b"third-party-derived movie")
            with patch.object(package, "ROOT", root), patch.object(native, "committed_build", return_value="a" * 40), \
                 patch.object(native, "dependency_notices", return_value=("dependency license fixture", {})), \
                 patch.object(native, "corresponding_source", return_value=(source, common_archive)), \
                 patch.object(native, "add_license_files", side_effect=inject_derived_movie), \
                 self.assertRaisesRegex(ValueError, "third-party-derived"):
                ui.pack(root / "MO2", "a" * 40, "test-assets", out, package.DEFAULT_BUDGET, False)

    def test_ui_rejects_unplanned_and_changed_installed_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            installed = self.fixture(root)
            extra = installed / "old-splash.dds"
            extra.write_bytes(b"obsolete")
            with self.assertRaisesRegex(ValueError, "complete build audit"):
                ui.verify_installed(root, root / "MO2")
            extra.unlink()
            (installed / "interface/startmenu.swf").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "build audit"):
                ui.verify_installed(root, root / "MO2")

    def test_generic_packer_refuses_a_bare_ui_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            installed = self.fixture(root)
            with patch.object(package, "assets_for", return_value=[package.Asset(ui.NAME, installed, "host-authored")]), \
                 patch.object(package, "instance_processes", return_value=[]), \
                 patch.object(sys, "argv", ["package_assets.py", "--tag", "test-assets", "--pack", "--facegen-ready",
                                           "--only", ui.NAME, "--output-dir", str(root / "out")]), \
                 self.assertRaisesRegex(ValueError, "package_ui.py"):
                package.main()


if __name__ == "__main__":
    unittest.main()
