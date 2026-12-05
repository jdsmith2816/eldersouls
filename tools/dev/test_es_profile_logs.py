"""The MO2 log mapper, loaded with a stub `mobase`, and how tools find a game's own logs.
Run with python -m unittest discover -s tools/dev -p test_es_profile_logs.py."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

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


def skse_header(started: float, game: Path) -> str:
    """The first lines SKSE writes: its start as a FILETIME, then the game's plugin directory."""
    ticks = int((started + 11644473600) * 1e7)
    return (f"SKSE64 runtime: initialize (version = 2.2.6 01064920 {ticks:016X}, os = 6.2 (9200))\n"
            "imagebase = 00007FF7C27D0000\nreloc mgr imagebase = 00007FF7C27D0000\n"
            f"config path = {game}\\Data\\SKSE\\skse.ini\nplugin directory = {game}\\Data\\SKSE\\Plugins\\\n"
            "scanning plugin directory\n")


class SkseLogTests(unittest.TestCase):
    """Two games run at once: the first holds skse64.log, the second writes skse64.log0."""

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(paths, "documents", lambda: root / "Documents"))
        self.skse = root / "Documents/My Games/Skyrim Special Edition/SKSE"
        self.skse.mkdir(parents=True)
        self.mo2, self.flat = root / "MO2/Stock Game", root / "lanes/flat/Game"
        self.write("skse64.log", 1000.0, self.mo2)
        self.write("skse64.log0", 1100.0, self.flat)

    def write(self, name: str, started: float, game: Path) -> None:
        (self.skse / name).write_text(skse_header(started, game), newline="\r\n")

    def test_each_game_gets_its_own_log_whichever_name_it_won(self):
        self.assertEqual(paths.skse_log(self.mo2, 990.0), self.skse / "skse64.log")
        self.assertEqual(paths.skse_log(self.flat, 1090.0), self.skse / "skse64.log0")

    def test_a_session_from_before_the_launch_is_not_the_games_log(self):
        self.assertIsNone(paths.skse_log(self.mo2, 1050.0))

    def test_a_restarted_game_reads_its_newest_session(self):
        self.write("skse64.log1", 1200.0, self.mo2)
        self.assertEqual(paths.skse_log(self.mo2, 990.0), self.skse / "skse64.log1")

    def test_a_log_without_its_start_stamp_names_no_session(self):
        (self.skse / "skse64.log2").write_text(skse_header(1200.0, self.flat).split("\n", 1)[1])
        self.assertIsNone(paths.skse_log(self.flat, 1150.0))


if __name__ == "__main__":
    unittest.main()
