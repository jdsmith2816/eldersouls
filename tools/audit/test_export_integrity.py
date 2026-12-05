"""Synthetic PEX/source pairs for the rebuild integrity gate."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.audit import export_integrity as audit
from tools.audit.test_script_conflicts import pex


class IntegrityTests(unittest.TestCase):
    def test_untouched_function_losing_array_initialization_is_flagged(self):
        original = pex(instructions=[(30, ["array", 10]), (13, ["::Value_var", "array"]), (26, [None])])
        rebuilt = pex(instructions=[(26, [None])])
        source = "Event OnInit()\nEndEvent\n"
        result = audit.compare_functions(original, rebuilt, source, source)
        row = next(r for r in result if r["function"] == "::oninit")
        self.assertEqual(row["status"], "unintended_change")
        self.assertTrue(row["shrank"])
        self.assertEqual(row["lost_opcodes"]["array_create"], 1)

    def test_intended_event_change_is_distinct_from_unintended_loss(self):
        original = pex(instructions=[(26, [None])])
        rebuilt = pex(instructions=[(13, ["::Value_var", 1]), (26, [None])])
        result = audit.compare_functions(original, rebuilt, "Event OnInit()\nEndEvent", "Event OnInit()\nValue=1\nEndEvent")
        self.assertEqual(result[0]["status"], "intended_change")

    def test_temporary_renaming_is_not_behavior_loss(self):
        original = pex(instructions=[(13, ["::temp0", 1]), (26, ["::temp0"])])
        rebuilt = pex(instructions=[(13, ["::temp88", 1]), (26, ["::temp88"])])
        result = audit.compare_functions(original, rebuilt, "Event OnInit()\nEndEvent", "Event OnInit()\nEndEvent")
        self.assertEqual(result[0]["status"], "identifier_only")
        self.assertEqual(result[0]["original_normalized_sha256"], result[0]["rebuilt_normalized_sha256"])

    def test_state_and_property_accessor_changes_are_separate_functions(self):
        before = """State Ready
Event OnInit()
EndEvent
EndState
Int Property Count
Int Function Get()
Return 1
EndFunction
EndProperty
"""
        after = before.replace("Return 1", "Return 2")
        self.assertEqual(audit.changed_functions(before, after), {"@property::count.get"})
        after = before.replace("Event OnInit()\n", "Event OnInit()\nCount=2\n")
        self.assertEqual(audit.changed_functions(before, after), {"ready::oninit"})

    def test_source_comment_change_does_not_allow_other_function_changes(self):
        before = "; old\nEvent OnInit()\nEndEvent"
        after = "; new\nEvent OnInit()\nEndEvent"
        self.assertFalse(audit.changed_functions(before, after))

    def test_staged_script_is_compared_without_reading_installed_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original, staged = root / "original.pex", root / "staged.pex"
            original.write_bytes(pex(instructions=[(26, [None])]))
            staged.write_bytes(pex(instructions=[(26, [None])]))
            pair = dict(group="serana", name="Fragment", original=audit.relative(original),
                        rebuilt="missing-installed.pex", original_text="Event OnInit()\nEndEvent",
                        patched_text="Event OnInit()\nEndEvent", patch="test")
            with patch.object(audit, "pairs", return_value=[pair]):
                result = audit.run(root, root, scripts=["fragment"], staged_scripts={"fragment": staged})
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["pairs"], 1)
            self.assertEqual(result["statuses"], {"unchanged": 1})

    def test_script_filter_skips_unselected_installed_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(audit, "pairs", return_value=[dict(group="serana", name="Other")]):
                result = audit.run(root, root, scripts=["Fragment"])
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["pairs"], 0)

    def test_comment_inside_function_does_not_approve_behavior_change(self):
        before = "Event OnInit()\n; old comment\nEndEvent"
        after = "Event OnInit()\n; new comment\nEndEvent"
        self.assertFalse(audit.changed_functions(before, after))

    def test_semicolon_inside_string_remains_behavior(self):
        before = 'Event OnInit()\nDebug.Trace("old;value")\nEndEvent'
        after = 'Event OnInit()\nDebug.Trace("new;value")\nEndEvent'
        self.assertEqual(audit.changed_functions(before, after), {"::oninit"})


if __name__ == "__main__":
    unittest.main()
