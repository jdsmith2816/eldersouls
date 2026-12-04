"""The MO2 log mapper, loaded with a stub `mobase`. Run with python -m unittest discover -s tools/dev -p test_es_profile_logs.py."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
import paths  # noqa: E402

PLUGIN = Path(__file__).resolve().parent / "mo2" / "es_profile_logs.py"


class Mapping:
    def __init__(self, source, destination, is_directory, create_target=False):
        self.source, self.destination = source, destination
        self.isDirectory, self.createTarget = is_directory, create_target


class IPluginFileMapper:
    def __init__(self):
        pass


def load_plugin():
    mobase = types.ModuleType("mobase")
    mobase.Mapping, mobase.IPluginFileMapper = Mapping, IPluginFileMapper
    mobase.VersionInfo = lambda *parts: parts
    sys.modules["mobase"] = mobase
    try:
        spec = importlib.util.spec_from_file_location("es_profile_logs", PLUGIN)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        del sys.modules["mobase"]
    return module.createPlugin()


class Organizer:
    """What MO2 hands the plugin: Qt paths use forward slashes."""

    def __init__(self, instance: Path, profile: str, my_games: Path):
        self.instance, self.profile, self.my_games = instance, profile, my_games

    def profileName(self):
        return self.profile

    def profilePath(self):
        return (self.instance / "profiles" / self.profile).as_posix()

    def managedGame(self):
        directory = types.SimpleNamespace(absolutePath=lambda: self.my_games.as_posix())
        return types.SimpleNamespace(documentsDirectory=lambda: directory)


class MapperTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.instance, self.my_games = root / "MO2", root / "Documents/My Games/Skyrim Special Edition"
        (self.instance / "plugins").mkdir(parents=True)
        (self.instance / paths.PROFILE_LOGS_PLUGIN).write_bytes(PLUGIN.read_bytes())
        for name in ("SKSE/skse64.log", "SKSE/plugins/InventoryFunctions.log", "Logs/Script/Papyrus.0.log",
                     "Logs/More Informative Console.log"):
            (self.my_games / name).parent.mkdir(parents=True, exist_ok=True)
            (self.my_games / name).write_text("the other game's log")

    def mappings(self, profile):
        (self.instance / "profiles" / profile).mkdir(parents=True, exist_ok=True)
        plugin = load_plugin()
        self.assertTrue(plugin.init(Organizer(self.instance, profile, self.my_games)))
        return [(Path(m.source), Path(m.destination), m.isDirectory, m.createTarget) for m in plugin.mappings()]

    def test_dev_profile_sends_new_and_existing_logs_into_the_profile(self):
        logs = self.instance / "profiles/Dev - Classic/logs"
        self.assertEqual(sorted(self.mappings("Dev - Classic")), sorted([
            (logs / "SKSE", self.my_games / "SKSE", True, True),
            (logs / "Logs", self.my_games / "Logs", True, True),
            (logs / "SKSE/skse64.log", self.my_games / "SKSE/skse64.log", False, False),
            (logs / "SKSE/plugins/InventoryFunctions.log", self.my_games / "SKSE/plugins/InventoryFunctions.log", False, False),
            (logs / "Logs/Script/Papyrus.0.log", self.my_games / "Logs/Script/Papyrus.0.log", False, False),
            (logs / "Logs/More Informative Console.log", self.my_games / "Logs/More Informative Console.log", False, False),
        ]))
        for folder in ("SKSE/plugins", "Logs/Script"):
            self.assertTrue((logs / folder).is_dir(), folder)
        self.assertEqual(paths.game_logs(self.instance, "Dev - Classic"), logs)

    def test_other_profiles_keep_the_native_folder(self):
        self.assertEqual(self.mappings("1. Elder Souls"), [])
        self.assertFalse((self.instance / "profiles/1. Elder Souls/logs").exists())
        self.assertEqual(paths.game_logs(self.instance, "1. Elder Souls"),
                         paths.documents() / "My Games" / "Skyrim Special Edition")

    def test_tools_read_the_native_folder_until_the_plugin_is_installed(self):
        (self.instance / paths.PROFILE_LOGS_PLUGIN).unlink()
        self.assertEqual(paths.game_logs(self.instance, "Dev - Classic"),
                         paths.documents() / "My Games" / "Skyrim Special Edition")

    def test_tools_follow_the_selected_profile(self):
        (self.instance / "ModOrganizer.ini").write_text("[General]\nselected_profile=@ByteArray(Dev - Classic)\n")
        self.assertEqual(paths.game_logs(self.instance), self.instance / "profiles/Dev - Classic/logs")


if __name__ == "__main__":
    unittest.main()
