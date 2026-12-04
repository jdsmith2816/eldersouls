"""UI plugin migration and declarative installation hooks, without instance writes."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import apply as upgrade


class PluginMigrationTests(unittest.TestCase):
    def entries(self):
        return [
            {"name": "UI.esp", "enabled": True, "after": "Preset.esp", "profiles": ["1. Elder Souls", "Dev - *"], "why": "fixture"},
            {"name": "Old.esp", "enabled": False, "profiles": ["1. Elder Souls", "Dev - *"], "why": "fixture"},
        ]

    def profile(self, root, name="1. Elder Souls"):
        profile = root / name
        profile.mkdir()
        (profile / "plugins.txt").write_bytes(b"\xef\xbb\xbf# keep\r\n*Preset.esp\r\n*Old.esp\r\n*Other.esp\r\n")
        (profile / "loadorder.txt").write_bytes(b"# keep\r\nPreset.esp\r\nOld.esp\r\nOther.esp\r\n")
        return profile

    def test_enable_disable_insert_preserve_order_encoding_and_repeat(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            profile = self.profile(Path(directory))
            before = {p: p.read_bytes() for p in profile.iterdir()}
            upgrade.update_plugins(profile, self.entries(), True)
            self.assertEqual(before, {p: p.read_bytes() for p in profile.iterdir()})
            upgrade.update_plugins(profile, self.entries(), False)
            self.assertEqual((profile / "plugins.txt").read_bytes(), b"\xef\xbb\xbf# keep\r\n*Preset.esp\r\n*UI.esp\r\nOld.esp\r\n*Other.esp\r\n")
            self.assertEqual((profile / "loadorder.txt").read_bytes(), b"# keep\r\nPreset.esp\r\nUI.esp\r\nOld.esp\r\nOther.esp\r\n")
            after = {p: p.read_bytes() for p in profile.iterdir()}
            upgrade.update_plugins(profile, self.entries(), False)
            self.assertEqual(after, {p: p.read_bytes() for p in profile.iterdir()})

    def test_existing_ui_stays_at_its_load_order_position(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            profile = self.profile(Path(directory))
            (profile / "plugins.txt").write_text("UI.esp\n*Preset.esp\n", encoding="utf-8")
            (profile / "loadorder.txt").write_text("UI.esp\nPreset.esp\n", encoding="utf-8")
            upgrade.update_plugins(profile, self.entries(), False)
            self.assertEqual((profile / "plugins.txt").read_text(), "*UI.esp\n*Preset.esp\n")
            self.assertEqual((profile / "loadorder.txt").read_text(), "UI.esp\nPreset.esp\n")

    def test_release_and_dev_profiles_only(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            for name, changed in (("1. Elder Souls", True), ("Dev - Classic", True), ("Dev - Other", True), ("Other", False)):
                profile = self.profile(root, name)
                before = {p: p.read_bytes() for p in profile.iterdir()}
                upgrade.update_plugins(profile, self.entries(), False)
                self.assertEqual(before != {p: p.read_bytes() for p in profile.iterdir()}, changed)

    def test_missing_load_order_anchor_leaves_both_files_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = self.profile(Path(directory))
            (profile / "loadorder.txt").write_text("Other.esp\n", encoding="utf-8")
            before = {p: p.read_bytes() for p in profile.iterdir()}
            with self.assertRaisesRegex(ValueError, "insertion anchor"):
                upgrade.update_plugins(profile, self.entries(), False)
            self.assertEqual(before, {p: p.read_bytes() for p in profile.iterdir()})

    def test_manifest_rejects_implicit_profiles_and_invalid_hook_paths(self):
        cases = (
            '[[plugin]]\nname="UI.esp"\nenabled=true\nwhy="missing profiles"\n',
            '[[mod]]\nname="Fixture"\nsource="build"\nabove="Base"\nwhy="fixture"\nhook="../outside.py"\n',
        )
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.toml"
            for text in cases:
                manifest.write_text(text, encoding="utf-8")
                with patch.object(upgrade, "MANIFEST", manifest), self.assertRaises(SystemExit):
                    upgrade.load_manifest()


class ModMigrationTests(unittest.TestCase):
    def test_filtered_successor_replaces_base_only_in_selected_profile(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / "modlist.txt"
            path.write_text("+Filtered dev copy\n+Base MCM\n+Other\n", encoding="utf-8")
            entry = {"name": "Filtered successor", "replaces": ["Base MCM"]}
            upgrade.update_modlist(path, [entry], {"Filtered dev copy", "Base MCM"}, False)
            self.assertEqual(path.read_text(), "-Filtered dev copy\n+Filtered successor\n-Base MCM\n+Other\n")

    def test_ui_mod_does_not_enter_comparison_or_editor_profiles(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            entry = {"name": "UI", "above": "Base", "profiles": ["1. Elder Souls", "Dev - Classic"]}
            for name in ("Dev - Original", "Dev - Recreation", "FaceGen - Classic"):
                profile = root / name
                profile.mkdir()
                path = profile / "modlist.txt"
                path.write_bytes(b"+Base\r\n")
                upgrade.update_modlist(path, [entry], set(), False)
                self.assertEqual(path.read_bytes(), b"+Base\r\n")


class HookTests(unittest.TestCase):
    def test_declarative_hook_imports_and_main_orders_preflight_install_apply(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            (root / "build").mkdir()
            hook = root / "hook.py"
            hook.write_text('''events = []
def preflight(mo2, dry):
    events.append(("preflight", mo2, dry))
def apply(mo2, dry):
    events.append(("apply", mo2, dry))
''', encoding="utf-8")
            entry = {"name": "Any name", "source": "build", "above": "Base", "hook": "hook.py"}
            with patch.object(upgrade, "ROOT", root):
                module = upgrade.load_hook(entry)
            with patch.object(upgrade, "ROOT", root), patch.object(upgrade, "MO2", root), \
                    patch.object(upgrade, "load_manifest", return_value={"mod": [entry]}), \
                    patch.object(upgrade, "load_hook", return_value=module), \
                    patch.object(upgrade, "install", side_effect=lambda e, dry: module.events.append(("install", root, dry))), \
                    patch.object(upgrade, "apply_overlay"), patch("sys.argv", ["apply.py", "--only", "Any name", "--dry-run"]):
                upgrade.main()
            self.assertEqual(module.events, [("preflight", root, True), ("install", root, True), ("apply", root, True)])

    def test_only_keeps_associated_plugin_changes(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            (root / "build").mkdir()
            profile = root / "profiles/1. Elder Souls"
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("+Base\n", encoding="utf-8")
            (profile / "plugins.txt").write_text("*Preset.esp\n", encoding="utf-8")
            (profile / "loadorder.txt").write_text("Preset.esp\n", encoding="utf-8")
            rows = PluginMigrationTests().entries()
            rows[0]["mod"] = "UI"
            rows[1]["mod"] = "Unselected"
            manifest = {"mod": [{"name": "UI", "source": "build", "above": "Base"}], "plugin": rows}
            with patch.object(upgrade, "ROOT", root), patch.object(upgrade, "MO2", root), \
                    patch.object(upgrade, "load_manifest", return_value=manifest), patch.object(upgrade, "install"), \
                    patch.object(upgrade, "instance_processes", return_value=[]), patch("sys.argv", ["apply.py", "--only", "UI"]):
                upgrade.main()
            self.assertEqual((profile / "plugins.txt").read_text(), "*Preset.esp\n*UI.esp\n")


if __name__ == "__main__":
    unittest.main()
