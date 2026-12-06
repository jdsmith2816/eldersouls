"""Scoped preparation tests. The real lane is never modified."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import package_assets as package

spec = importlib.util.spec_from_file_location("classic_compile", HERE / "compile.py")
compiler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compiler)
import paths


class PreparationTests(unittest.TestCase):
    def test_settings_exclude_authoring_and_keep_game_sources(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in (compiler.PROFILE, "Dev - Classic", "FaceGen - Classic"):
                profile = root / "profiles" / name
                profile.mkdir(parents=True)
                (profile / "modlist.txt").write_text("+Runtime\n+Archived\n-DevBench (dev only)\n")
            mod = root / "mods" / "Runtime"
            mod.mkdir(parents=True)
            (mod / "symbols.pdb").write_bytes(b"debug")
            archived = root / "mods" / "Archived"
            archived.mkdir(parents=True)
            (archived / "meta.ini").write_text("[General]\ninstallationFile=Archived.7z\n")
            (archived / "archived.pdb").write_bytes(b"debug")
            settings = compiler.settings_for(root, root.parent / "downloads", root.parent / "out.wabbajack", "1.0.0.0")
            self.assertEqual(settings["Profile"], compiler.PROFILE)
            self.assertEqual(settings["AdditionalProfiles"], [])
            self.assertTrue(settings["UseGamePaths"])
            self.assertEqual(settings["Game"], "SkyrimSpecialEdition")
            self.assertEqual(settings["NoMatchInclude"], [])
            self.assertIn("mods\\DevBench (dev only)", settings["Ignore"])
            for name in ("Debug Menu (dev only)", "Debug Menu Harness (dev only)", "MCM Helper (dev only)"):
                self.assertIn("mods\\" + name, settings["Ignore"])
            self.assertIn("mods\\Runtime\\symbols.pdb", settings["Ignore"])
            self.assertNotIn("mods\\Archived\\archived.pdb", settings["Ignore"])
            self.assertEqual(compiler.shipped_pdbs(settings), {"mods\\Archived\\archived.pdb": "Archived.7z"})
            inlined = compiler.settings_for(root, root.parent, root.parent / "out.wabbajack", "1.0.0.0", ["mods\\Archived"])
            with self.assertRaisesRegex(ValueError, "PDB would be inlined"):
                compiler.shipped_pdbs(inlined)
            self.assertIn("profiles\\FaceGen - Classic", settings["Ignore"])
            self.assertIn("Game Folder Files", settings["Ignore"])
            self.assertIn("plugins\\es_profile_logs.py", settings["Ignore"])
            for name in compiler.DEV_MODS:
                (root / "profiles" / compiler.PROFILE / "modlist.txt").write_text("+" + name + "\n")
                with self.assertRaisesRegex(ValueError, "authoring mods"):
                    compiler.settings_for(root, root.parent, root.parent / "out.wabbajack", "1.0.0.0")

    def test_list_owned_repairs_are_inlined_without_archives(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            names = (
                "Elder Souls - Death", "Open Animation Replacer - ES Config",
                "Elder Souls - CFTO Missing Fragment", "Elder Souls - Creature Script Fixes",
                "Elder Souls - Dragon Disarm", "Elder Souls - Landscape Fixes",
                "Elder Souls - Monsters Fixes", "Elder Souls - Relics of Hyrule Collision",
                "Elder Souls - MCM Configuration (Elder Souls - UI)",
                "Elder Souls - Texture Path Fixes", "Elder Souls - Venom Sac Collision",
                "Elder Souls - Tree Placement",
                "Elder Souls - Wintersun Collision",
            )
            profile = root / "profiles" / compiler.PROFILE
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("".join("+" + name + "\n" for name in names))
            for name in (*names, "Elder Souls - Water Material Fix", "Unlisted"):
                (root / "mods" / name).mkdir(parents=True)
            original = root / "original.wabbajack"
            with zipfile.ZipFile(original, "w") as archive:
                archive.writestr("modlist", json.dumps({"Directives": []}))
            with patch.object(compiler, "WABBAJACK", original):
                settings = compiler.settings_for(
                    root, root.parent, root.parent / "out.wabbajack", "1",
                    compiler.inlined_folders(root),
                )
            self.assertEqual(settings["NoMatchInclude"], sorted("mods\\" + name for name in names))
            self.assertNotIn("mods\\Elder Souls - Water Material Fix", settings["NoMatchInclude"])
            self.assertNotIn("mods\\Unlisted", settings["NoMatchInclude"])

    def test_fnis_proxy_is_inline_and_allgud_requires_its_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            names = ("Elder Souls - Nemesis Output", "Elder Souls - ALLGUD Output")
            for name, plugin in zip(names, ("FNIS.esp", "AllGUD - Alternate Textures Patch.esp")):
                folder = root / "mods" / name
                folder.mkdir(parents=True)
                (folder / plugin).write_bytes(b"generated")
            original = root / "original.wabbajack"
            with zipfile.ZipFile(original, "w") as archive:
                archive.writestr("modlist", json.dumps({"Directives": []}))
            with patch.object(compiler, "WABBAJACK", original):
                inline = compiler.inlined_folders(root)
            self.assertIn("mods\\Elder Souls - Nemesis Output\\FNIS.esp", inline)
            self.assertNotIn(
                "mods\\Elder Souls - ALLGUD Output\\AllGUD - Alternate Textures Patch.esp", inline)
            profile = root / "profiles/1. Elder Souls"
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("".join("+" + name + "\n" for name in names))
            manifest = root / "tools/upgrade/manifest.toml"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("")
            with patch.object(package, "ROOT", root):
                assets = {row.name: row for row in package.assets_for(root, False)}
            self.assertEqual(assets["Elder Souls - ALLGUD Output"].policy, "host-generated")

    def test_editor_files_require_the_instances_own_deployment_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "MO2"
            profile = source / "profiles" / compiler.PROFILE
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("+Runtime\n")
            game = source / "Stock Game"
            game.mkdir()
            records = root / ".scratch" / "facegen" / "editor-deployment"
            wrong = records / "lanes" / "authoring"
            wrong.mkdir(parents=True)
            manifest = json.dumps({"files": {"CreationKit.exe": {"deployed": "editor"},
                                              "shared.dll": {"deployed": "dependency"}}})
            (wrong / "manifest.json").write_text(manifest)
            with patch.object(paths, "ROOT", root), patch.object(paths, "EDITOR_DEPLOYMENT", records):
                for relative in ("CreationKit.exe", "ckpe_loader.exe", "Data/CreationKit.esm",
                                 "flowchartx64.dll", "p4com64.dll"):
                    with self.subTest(relative=relative):
                        editor = game / relative
                        editor.parent.mkdir(parents=True, exist_ok=True)
                        editor.write_text("editor")
                        with self.assertRaises(ValueError):
                            compiler.settings_for(source, root / "downloads", root / "out.wabbajack", "1")
                        editor.unlink()
                (game / "CreationKit.exe").write_text("editor")
                (game / "shared.dll").write_text("dependency")
                wrong.rename(records / "MO2")
                settings = compiler.settings_for(source, root / "downloads", root / "out.wabbajack", "1")
                self.assertIn("Stock Game\\CreationKit.exe", settings["Ignore"])
                self.assertIn("Stock Game\\shared.dll", settings["Ignore"])

    def test_shipped_pdb_must_match_its_archive(self):
        if not compiler.SEVENZIP or not compiler.SEVENZIP.is_file():
            self.fail("Wabbajack bundled 7z is required for the archive match test")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            downloads = root / "downloads"
            (downloads / "staging" / "SKSE").mkdir(parents=True)
            (downloads / "staging" / "SKSE" / "game.pdb").write_bytes(b"symbols")
            subprocess.run([str(compiler.SEVENZIP), "a", str(downloads / "Archived.7z"), "SKSE"],
                           cwd=downloads / "staging", check=True, capture_output=True)
            mod = root / "MO2" / "mods" / "Archived" / "SKSE"
            mod.mkdir(parents=True)
            (mod / "game.pdb").write_bytes(b"symbols")
            shipped = {"mods\\Archived\\SKSE\\game.pdb": "Archived.7z"}
            compiler.verify_pdb_sources(root / "MO2", downloads, shipped)
            (mod / "game.pdb").write_bytes(b"rebuilt")
            with self.assertRaisesRegex(ValueError, "matches no file"):
                compiler.verify_pdb_sources(root / "MO2", downloads, shipped)

    def test_unresolved_log_becomes_packaging_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            log = Path(temporary) / "compile.log"
            log.write_text("[WARN]      mods\\Elder Souls - Patches\\Synthesis.esp - No Match in Stack\n"
                           "[WARN]      Stock Game\\unknown.dll - No Match in Stack\n"
                           "[CRITICAL] Exiting due to no way to compile these files\n")
            report = compiler.summarize(log)
            self.assertEqual(len(report["unresolved"]), 2)
            self.assertEqual(report["unresolved"][0]["path"], "mods\\Elder Souls - Patches\\Synthesis.esp")
            self.assertEqual(len(report["diagnostics"]), 1)

    def test_independent_parts_meta_hashes_and_rerun(self):
        if not package.SEVENZIP or not package.SEVENZIP.is_file():
            self.fail("Wabbajack bundled 7z is required for the real packing test")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input"
            (source / "nested").mkdir(parents=True)
            for index in range(3):
                (source / "nested" / f"file{index}.bin").write_bytes(bytes(range(250)) * 4)
            (source / "meta.ini").write_text("not shipped")
            (source / "debug.pdb").write_text("not shipped")
            out = root / "assets"
            command = [sys.executable, str(HERE / "package_assets.py"), "--tag", "test-assets",
                       "--source-folder", str(source), "--output-dir", str(out),
                       "--max-archive-bytes", "1500", "--pack"]
            first = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            before = json.loads((out / "manifest.json").read_text())
            self.assertEqual(len(before["archives"]), 3)
            self.assertEqual(before["raw_bytes"], 3000)
            for row in before["archives"]:
                self.assertLess(row["bytes"], package.LIMIT)
                self.assertEqual(row["sha256"], package.sha256(out / row["file"]))
                self.assertEqual(package.check_meta(out / (row["file"] + ".meta")), ("Http", row["url"]))
                self.assertEqual(len(row["files"]), 1)
            mtimes = [(out / row["file"]).stat().st_mtime_ns for row in before["archives"]]
            second = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            after = json.loads((out / "manifest.json").read_text())
            self.assertEqual(before, after)
            self.assertEqual(mtimes, [(out / row["file"]).stat().st_mtime_ns for row in after["archives"]])
            (source / "nested/file0.bin").write_bytes(b"changed" * 100)
            third = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(third.returncode, 0, third.stdout + third.stderr)
            changed = json.loads((out / "manifest.json").read_text())
            self.assertNotEqual(before["archives"][0]["file"], changed["archives"][0]["file"])
            self.assertEqual(before["archives"][1:][0]["file"], changed["archives"][1:][0]["file"])

    def test_patch_fallbacks_do_not_rehost_unapproved_mods(self):
        with tempfile.TemporaryDirectory() as temporary:
            instance = Path(temporary)
            for name in ("Elder Souls - Patches", "Dark Souls 3 Weapon Pack",
                         "Dear Diary - Custom Skills Fix", "Third Party"):
                (instance / "mods" / name).mkdir(parents=True)
            rows = package.patch_fallbacks(instance, {
                "mods/elder souls - patches/synthesis.esp",
                "mods/dark souls 3 weapon pack/model.nif",
                "mods/dear diary - custom skills fix/interface/statsmenu.swf",
                "mods/third party/file.dll",
            })
            self.assertEqual({row.name for row in rows},
                             {"Elder Souls - Patches", "Dark Souls 3 Weapon Pack",
                              "Dear Diary - Custom Skills Fix"})

    def test_manifest_host_false_excludes_assets_and_patch_fallbacks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            names = ("Elder Souls - Death - Recovery Animations", "Elder Souls - Future Never Hosted", "Elder Souls - Pandora Output")
            profile = root / "profiles/1. Elder Souls"
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("".join("+" + name + "\n" for name in (*names, "Elder Souls - Death")))
            for name in (*names, "Elder Souls - Death"):
                (root / "mods" / name).mkdir(parents=True)
            manifest = root / "tools/upgrade/manifest.toml"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("".join(f'[[mod]]\nname = "{name}"\nsource = "build"\nhost = false\n' for name in names)
                                + '[[mod]]\nname = "Elder Souls - Death"\nsource = "build"\n')
            with patch.object(package, "ROOT", root):
                assets = {row.name for row in package.assets_for(root, False)}
                self.assertTrue(assets.isdisjoint(names))
                self.assertIn("Elder Souls - Death", assets)
                fallbacks = package.patch_fallbacks(root, {f"mods/{name}/clip.hkx" for name in (*names, "Elder Souls - Death")})
                self.assertEqual({row.name for row in fallbacks}, {"Elder Souls - Death"})
            with self.assertRaisesRegex(ValueError, "boolean"):
                package.host_exclusions({"mod": [{"name": "Bad flag", "host": "false"}]})

    def test_only_inventories_the_selected_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            lod, grass = root / "LOD", root / "Grass"
            lod.mkdir()
            grass.mkdir()
            (lod / "mesh.bto").write_bytes(b"lod")
            (grass / "cache.cgid").write_bytes(b"grass")
            assets = [package.Asset("LOD", lod, "host-generated"),
                      package.Asset("Grass", grass, "host-generated")]
            out = root / "out"
            with patch.object(package, "assets_for", return_value=assets), patch.object(
                    sys, "argv", ["package_assets.py", "--tag", "test", "--only", "LOD",
                                  "--output-dir", str(out)]):
                self.assertEqual(package.main(), 0)
            manifest = json.loads((out / "inventory.json").read_text())
            self.assertEqual([row["asset"] for row in manifest["assets"]], ["LOD"])
            self.assertEqual(manifest["raw_bytes"], 3)

    def test_only_rejects_unknown_output_names(self):
        with patch.object(package, "assets_for", return_value=[]), patch.object(
                sys, "argv", ["package_assets.py", "--tag", "test", "--only", "Missing"]):
            with self.assertRaises(SystemExit) as error:
                package.main()
            self.assertEqual(error.exception.code, 2)

    def test_generic_packer_rejects_bare_native_dll(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "Native"
            source.mkdir()
            (source / "plugin.dll").write_bytes(b"native")
            with patch.object(sys, "argv", ["package_assets.py", "--tag", "test", "--pack",
                                           "--source-folder", str(source),
                                           "--output-dir", str(root / "out")]):
                with self.assertRaisesRegex(ValueError, "package_plugins.py --source-commit"):
                    package.main()

    def test_oversize_single_file_is_not_a_broken_volume(self):
        with tempfile.TemporaryDirectory() as temporary:
            file = Path(temporary) / "large.dds"
            file.write_bytes(b"x" * 2048)
            with self.assertRaisesRegex(ValueError, "Single file exceeds"):
                package.partition([file], 1024)


if __name__ == "__main__":
    unittest.main()
