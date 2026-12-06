"""Death release provenance and license checks on isolated inputs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_assets as package
import package_death as death
import package_native as native


class DeathPackageTests(unittest.TestCase):
    def fixture(self, root):
        instance = root / "MO2"
        stage = root / "stage"
        stage.mkdir()
        installed = instance / "mods" / death.CORE / "SKSE/Plugins/ElderSoulsDeath.dll"
        installed.parent.mkdir(parents=True)
        installed.write_bytes(b"release DLL fixture")
        source = stage / "release.dll"
        source.write_bytes(installed.read_bytes())
        receipt = {"files": [{"path": installed.relative_to(root).as_posix(),
                              "sha256": package.sha256(installed)}]}
        (stage / "installed.json").write_text(json.dumps(receipt))
        assets = [package.Asset(death.CORE, installed.parents[2], "host-authored")]
        plan = [(source, death.CORE + "/SKSE/Plugins/ElderSoulsDeath.dll")]
        return instance, stage, installed, assets, plan

    def test_receipt_and_installer_source_must_both_match(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance, stage, installed, assets, plan = self.fixture(root)
            result = death.verify_installed(root, instance, stage, plan, assets)
            self.assertEqual(len(result["files"]), 1)
            plan[0][0].write_bytes(b"different build")
            with self.assertRaisesRegex(ValueError, "differs from installer source or receipt"):
                death.verify_installed(root, instance, stage, plan, assets)
            plan[0][0].write_bytes(installed.read_bytes())
            installed.write_bytes(b"changed installed DLL")
            with self.assertRaisesRegex(ValueError, "differs from installer source or receipt"):
                death.verify_installed(root, instance, stage, plan, assets)

    def test_unplanned_and_missing_payloads_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance, stage, installed, assets, plan = self.fixture(root)
            unexpected = installed.parent / "dev-only.json"
            unexpected.write_text("{}")
            with self.assertRaisesRegex(ValueError, "not in the installer plan"):
                death.verify_installed(root, instance, stage, plan, assets)
            unexpected.unlink()
            installed.unlink()
            with self.assertRaisesRegex(ValueError, "complete installer plan"):
                death.verify_installed(root, instance, stage, plan, assets)

    def test_never_host_animation_and_dummy_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance, stage, installed, assets, plan = self.fixture(root)
            for name, data, message in [("clip.hkx", b"animation", "Never-host"),
                                        ("dummy.esp", b"RECONSTRUCTION DUMMY", "Reconstruction dummy")]:
                file = installed.parent / name
                file.write_bytes(data)
                source = stage / name
                source.write_bytes(data)
                relative = file.relative_to(instance / "mods").as_posix()
                receipt = json.loads((stage / "installed.json").read_text())
                receipt["files"].append({"path": file.relative_to(root).as_posix(), "sha256": package.sha256(file)})
                (stage / "installed.json").write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError, message):
                    death.verify_installed(root, instance, stage, [*plan, (source, relative)], assets)
                file.unlink()

    def test_never_host_policy_cannot_be_overridden(self):
        manifest = {"mod": [{"name": "Excluded", "host": True, "never_host": True},
                             {"name": "Also excluded", "host": False}]}
        self.assertEqual(package.host_exclusions(manifest),
                         {"excluded", "also excluded", "elder souls - death - recovery animations"})
        self.assertIn("elder souls - death - recovery animations", package.host_exclusions({}))
        with self.assertRaisesRegex(ValueError, "boolean"):
            package.host_exclusions({"mod": [{"name": "Invalid", "never_host": "yes"}]})

    def test_dependency_license_inventory_and_diagnostics_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "plugins/build"
            build.mkdir(parents=True)
            names = ["commonlib-shared", "directxmath", "directxtk", "inih",
                     "rapidcsv", "simpleini", "spdlog", "xbyak"]
            (root / "plugins/vcpkg.json").write_text(json.dumps({"dependencies": names}))
            (build / "build.ninja").write_text(
                "build elder-souls-death\\ElderSoulsDeath.dll other: LINK input\n"
                "  LINK_LIBRARIES = commonlib\\CommonLibSSE.lib spdlog.lib DirectXTK.lib\n")
            cache = build / "CMakeCache.txt"
            cache.write_text("ES_DEATH_DIAGNOSTICS:BOOL=OFF\nSKSE_SUPPORT_PATCH_SAFETY:BOOL=ON\n")
            for name in names:
                share = build / "vcpkg_installed/x64-windows-static-md/share" / name
                share.mkdir(parents=True)
                (share / "copyright").write_text(name + " license text fixture")
                (share / "vcpkg.spdx.json").write_text(json.dumps({"packages": [{"name": name}]}))
            commonlib = root / "plugins/extern/CommonLibSSE-NG"
            (commonlib / "extern/openvr").mkdir(parents=True)
            (commonlib / "COPYING.txt").write_text("GPL text fixture")
            (commonlib / "EXCEPTIONS.md").write_text("CommonLib exception fixture")
            (commonlib / "extern/openvr/LICENSE").write_text("OpenVR license fixture")
            hde = build / "_deps/hde64-src"
            hde.mkdir(parents=True)
            (hde / "LICENSE.txt").write_text("hde64 license fixture")
            spdlog = build / "vcpkg_installed/x64-windows-static-md/include/spdlog"
            spdlog.mkdir(parents=True)
            (spdlog / "tweakme.h").write_text("#define SPDLOG_USE_STD_FORMAT\n")
            text, evidence = native.dependency_notices(root, build, death.NATIVE)
            for name in names:
                self.assertIn(name + " license text fixture", text)
            for marker in ("GPL text fixture", "CommonLib exception fixture", "OpenVR license fixture", "hde64 license fixture"):
                self.assertIn(marker, text)
            self.assertEqual(set(evidence["packages"]), set(names))
            self.assertIn("CommonLibSSE.lib", evidence["link_inputs"])
            cache.write_text("ES_DEATH_DIAGNOSTICS:BOOL=ON\n")
            with self.assertRaisesRegex(ValueError, "ES_DEATH_DIAGNOSTICS"):
                native.dependency_notices(root, build, death.NATIVE)

    def test_zip_entries_are_repeatable(self):
        with tempfile.TemporaryDirectory() as temporary:
            first, second = (Path(temporary) / name for name in ("first.zip", "second.zip"))
            for path in (first, second):
                with zipfile.ZipFile(path, "w") as archive:
                    native.zip_entry(archive, "COMMIT.txt", b"a" * 40)
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_license_files_are_in_the_real_packed_payload_with_a_running_game(self):
        if not package.SEVENZIP or not package.SEVENZIP.is_file():
            self.fail("Wabbajack bundled 7z is required")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance, stage, installed, assets, plan = self.fixture(root)
            original_dll = installed.read_bytes()
            out = root / "out"
            out.mkdir()
            profile = instance / "profiles/1. Elder Souls"
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("+" + death.CORE + "\n")
            manifest = root / "tools/upgrade/manifest.toml"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("mod = []\n")
            commonlib = root / "plugins/extern/CommonLibSSE-NG"
            commonlib.mkdir(parents=True)
            (commonlib / "COPYING.txt").write_text("GPL-3.0 text fixture\n")
            (commonlib / "EXCEPTIONS.md").write_text("CommonLib exceptions fixture\n")
            (root / "LICENSE.md").write_text("MIT license fixture\n")
            source, common = out / "SOURCE.zip", out / "CommonLib-Source.zip"
            with zipfile.ZipFile(source, "w") as archive:
                native.zip_entry(archive, "COMMIT.txt", b"a" * 40)
            common.write_bytes(b"source fixture")
            built_dll = root / "plugins/build/elder-souls-death/ElderSoulsDeath.dll"
            built_dll.parent.mkdir(parents=True)
            built_dll.write_bytes(installed.read_bytes())
            real_run = subprocess.run
            with patch.object(package, "ROOT", root), patch.object(package, "instance_processes", return_value=["Skyrim"]), \
                 patch.object(package, "assets_for", return_value=assets), \
                 patch.object(native, "committed_build", return_value="a" * 40), \
                 patch.object(death.subprocess, "run", wraps=subprocess.run) as run, \
                 patch.object(native, "dependency_notices", return_value=("library licenses fixture", {})), \
                 patch.object(native, "corresponding_source", return_value=(source, common)), \
                 patch.dict(sys.modules, {"install": type("Installer", (), {"plan": staticmethod(lambda _: (plan, []))})}):
                run.side_effect = lambda command, **kwargs: (subprocess.CompletedProcess(command, 0)
                    if command[0] == sys.executable else real_run(command, **kwargs))
                result = death.pack(instance, stage, "a" * 40, "test-assets", out, package.DEFAULT_BUDGET, False)
                copyfile = death.shutil.copyfile
                def change_installed_after_copy(source, destination):
                    result = copyfile(source, destination)
                    if Path(source) == installed:
                        installed.write_bytes(b"concurrent installed change")
                    return result
                with patch.object(death.shutil, "copyfile", side_effect=change_installed_after_copy):
                    with self.assertRaises(ValueError):
                        death.pack(instance, stage, "a" * 40, "test-assets", out, package.DEFAULT_BUDGET, False)
            record = result["archives"][0]
            names = {row["path"] for row in record["files"]}
            self.assertTrue({"LICENSE", "NOTICE", "THIRD_PARTY_NOTICES", "SOURCE.zip"} <= names)
            extracted = root / "extracted"
            subprocess.run([str(package.SEVENZIP), "x", "-y", "-o" + str(extracted), str(out / record["file"])],
                           check=True, capture_output=True)
            self.assertEqual((extracted / "SKSE/Plugins/ElderSoulsDeath.dll").read_bytes(), original_dll)
            self.assertNotEqual(installed.read_bytes(), original_dll)
            self.assertIn("MIT license fixture", (extracted / "LICENSE").read_text())
            self.assertIn("GPL-3.0 text fixture", (extracted / "LICENSE").read_text())
            self.assertIn("CommonLib exceptions fixture", (extracted / "LICENSE").read_text())
            self.assertEqual(package.check_meta(out / (record["file"] + ".meta")), ("Http", record["url"]))
            with zipfile.ZipFile(extracted / "SOURCE.zip") as archive:
                self.assertEqual(archive.read("COMMIT.txt"), b"a" * 40)


if __name__ == "__main__":
    unittest.main()
