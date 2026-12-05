"""Offline tests of the generator's row merge and current-fixture rule. These do not build or certify a save."""
import os
from pathlib import Path
import tempfile
import unittest

from make_fixtures import Session, check_definitions, fixture_fingerprint, is_current, merge_rows, save_stat


class FakeSession(Session):
    def __init__(self, names):
        super().__init__({"messages": []}, None, None, 0)
        self.names = names

    def papyrus(self, script, function, args=(), target=None, label=None):
        if function == "GetFormFromFile":
            return {"formId": f"0x{0x02000000 + args[0]:08X}"}
        return {("GetModByName", "Dawnguard.esm"): 2, ("GetModByName", "Light.esp"): 255, ("GetLightModByName", "Light.esp"): 3}[function, args[0]]


class MergeRowsTests(unittest.TestCase):
    def test_row_definition_resolves_names_forms_and_console_text(self):
        session = FakeSession({"victim1": "0xFF0013F7", "cell": {"formId": "0x0000961B", "editorId": "Hall"}})
        self.assertEqual(session.resolve({"bed": {"formId": "Light.esp:000801"}}), {"bed": {"formId": "0xFE003801"}})
        definitions = {"rows": {"kill-melee": {
            "victims": ["$victim1"], "source_cell": "$cell", "expected_award": 0,
            "actions": {"stimulus": [
                {"tool": "papyrus", "args": {"script": "Actor", "function": "StartCombat", "self": {"form": "$victim1"},
                                             "args": [{"form": "Dawnguard.esm:00283B"}]}},
                {"tool": "console", "args": {"command": "${victim1}.setav health 1; prid ${Dawnguard.esm:00283B}"}}]}}}}
        rows = {"kill-melee": {"save": "old", "lich": "0xFF00148C"}}
        merge_rows(session, definitions, {"save": "ES228_Attribution", "rows": ["kill-melee"]}, {"victims": ["0xFF0013F7", "0xFF00141F"]}, rows)
        row = rows["kill-melee"]
        self.assertEqual(row["save"], "ES228_Attribution")
        self.assertEqual(row["lich"], "0xFF00148C")
        self.assertEqual(row["victims"], ["0xFF0013F7"], "the row definition overrides the fixture's runner field")
        self.assertEqual(row["source_cell"], {"formId": "0x0000961B", "editorId": "Hall"})
        stimulus = row["actions"]["stimulus"]
        self.assertEqual(stimulus[0]["args"]["self"], {"form": "0xFF0013F7"})
        self.assertEqual(stimulus[0]["args"]["args"], [{"form": "0x0200283B"}])
        self.assertEqual(stimulus[1]["args"]["command"], "FF0013F7.setav health 1; prid 0200283B")

    def test_window_fixture_adds_capture_saves_without_touching_rows(self):
        rows = {"entry-shaders": {"save": "ES228_Base"}}
        merge_rows(FakeSession({}), {}, {"save": "ES228_WindowThalmor", "window": "thalmor-embassy", "captures": ["E0300", "E0301"]}, {}, rows)
        self.assertEqual(rows, {"entry-shaders": {"save": "ES228_Base", "capture_saves": {"E0300": "ES228_WindowThalmor", "E0301": "ES228_WindowThalmor"}}})


class CheckDefinitionsTests(unittest.TestCase):
    def test_lists_rows_a_full_build_would_leave_incomplete(self):
        definitions = {"new_game_roots": ["Root"], "rows": {"standing": {"actions": {"stimulus": [{"capture": True}]}}},
                       "fixtures": [{"save": "Base", "from": "Root", "rows": ["standing", "fall"]}]}
        problems = check_definitions(definitions)
        self.assertNotIn("standing", problems)
        self.assertEqual(problems["fall"], ["actions.stimulus"])
        self.assertEqual(problems["grave"], ["fixture"])
        self.assertNotIn("werebear", problems, "a not-applicable row never needs a fixture")

    def test_refuses_a_chain_without_a_new_game_root(self):
        definitions = {"new_game_roots": ["Root"], "rows": {}, "fixtures": [{"save": "Base", "from": "ClassicSmoke"}]}
        with self.assertRaises(SystemExit):
            check_definitions(definitions)


class MainMenuTests(unittest.TestCase):
    def test_the_main_menu_as_the_game_shows_it_is_ready_for_a_load(self):
        session = FakeSession({})
        # The menus DevBench listed at the main menu on 2026-12-04; the Fader Menu stays open there.
        main_menu = ["Mist Menu", "Fader Menu", "LockOnMenu", "Main Menu", "Cursor Menu"]
        for menus, ready in (({"openMenus": main_menu, "messageBoxOpen": False}, True),
                             ({"openMenus": [*main_menu, "Loading Menu"], "messageBoxOpen": False}, False),
                             ({"openMenus": main_menu, "messageBoxOpen": True}, False)):
            session.menus = lambda menus=menus: menus
            with self.subTest(menus=menus):
                self.assertEqual(session.menu_idle(), ready)


class CurrentFixtureTests(unittest.TestCase):
    """A verified fixture is skipped only while nothing it was built from has changed."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.saves = Path(directory.name)
        for name in ("Root", "Base", "Child"):
            (self.saves / f"{name}.ess").write_bytes(name.encode())
        self.definitions = {"new_game_roots": ["Root"], "messages": [],
                            "fixtures": [{"save": "Base", "from": "Root", "steps": [{"settle": 1}]},
                                         {"save": "Child", "from": "Base", "steps": [{"settle": 2}]}]}

    def build(self, install="install-1"):
        """The report a build writes: each fixture's fingerprint, its verified save, and its baseline."""
        report = {}
        for fixture in self.definitions["fixtures"]:
            report[fixture["save"]] = {"passed": True, "baseline": {}, "save_stat": save_stat(self.saves / f"{fixture['save']}.ess"),
                                       "fingerprint": fixture_fingerprint(self.definitions, fixture, report, self.saves, install)}
        return report

    def current(self, report, name, install="install-1"):
        fixture = next(item for item in self.definitions["fixtures"] if item["save"] == name)
        return is_current(report[name], fixture_fingerprint(self.definitions, fixture, report, self.saves, install), self.saves / f"{name}.ess")

    def test_unchanged_inputs_are_current(self):
        report = self.build()
        self.assertTrue(self.current(report, "Base"))
        self.assertTrue(self.current(report, "Child"))

    def test_another_install_makes_every_fixture_stale(self):
        report = self.build()
        self.assertFalse(self.current(report, "Base", install="install-2"))

    def test_changed_steps_make_the_fixture_and_its_descendants_stale(self):
        report = self.build()
        self.definitions["fixtures"][0]["steps"].append({"settle": 3})
        self.assertFalse(self.current(report, "Base"))
        base = self.definitions["fixtures"][0]
        report["Base"]["fingerprint"] = fixture_fingerprint(self.definitions, base, report, self.saves, "install-1")
        self.assertFalse(self.current(report, "Child"), "a rebuilt source save carries a new fingerprint")

    def test_a_new_root_save_or_a_touched_fixture_save_is_stale(self):
        report = self.build()
        os.utime(self.saves / "Child.ess", ns=(1, 1))
        self.assertFalse(self.current(report, "Child"))
        (self.saves / "Root.ess").write_bytes(b"a new game")
        self.assertFalse(self.current(report, "Base"))

    def test_a_failed_or_baseline_free_fixture_is_never_current(self):
        report = self.build()
        report["Base"]["passed"] = False
        self.assertFalse(self.current(report, "Base"))
        report = self.build()
        del report["Child"]["baseline"]
        self.assertFalse(self.current(report, "Child"))


class BedInputTests(unittest.TestCase):
    def test_bed_step_resolves_reference_and_uses_real_input(self):
        from unittest.mock import Mock
        session = FakeSession({})
        session.open_bed = Mock()
        session.run_step({"bed": "Skyrim.esm:083180"})
        session.open_bed.assert_called_once_with({"form": "0x02083180"})


if __name__ == "__main__":
    unittest.main()
