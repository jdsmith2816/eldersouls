"""Check the built effect-key defaults and unchanged compiled behavior."""
from __future__ import annotations

from copy import deepcopy
import struct
import sys
import unittest

import build

sys.path.insert(0, str(build.HERE.parent / "death"))
from scan.papyrus import pex
from esp_edit import Plugin


def canonical(value):
    if isinstance(value, dict):
        return {key: canonical(sorted(child) if key == "locals" else child)
                for key, child in value.items() if key != "offset"}
    if isinstance(value, list):
        rows = [canonical(child) for child in value]
        if rows and all(isinstance(row, dict) and "name" in row for row in rows):
            rows.sort(key=lambda row: row["name"].lower())
        return rows
    return value


class EffectKeyTests(unittest.TestCase):
    def check_script(self, mod, name, variable, key, reset=False):
        source = build.MO2 / "mods" / mod / "scripts" / (name + ".pex")
        output = build.HERE / "dist/mcm/scripts" / source.name
        original = pex(source.read_bytes())["objects"]
        expected = deepcopy(original)
        changes = 0
        resets = 0
        for obj in expected:
            for row in obj["variables"]:
                if row["name"].lower() == variable.lower():
                    self.assertEqual(row["value"], {"kind": 3, "value": 34})
                    row["value"]["value"] = key
                    changes += 1
            if reset:
                for state in obj["states"]:
                    for function in state["functions"]:
                        for instruction in function["instructions"]:
                            args = instruction["args"]
                            if instruction["op"] == "assign" and args[0]["value"].lower() == variable.lower() and args[1]["value"] == 34:
                                self.assertEqual(function["name"].lower(), "onoptiondefault")
                                args[1]["value"] = key
                                resets += 1
        self.assertEqual(changes, 1)
        self.assertEqual(resets, int(reset))
        self.assertEqual(canonical(pex(output.read_bytes())["objects"]), canonical(expected))

    def test_gimmick_initial_and_reset_defaults_are_h_and_no_other_code_changes(self):
        self.check_script("GLENMORIL", "revmcmscript", "_GimmickKey", 35, reset=True)

    def test_storm_gate_property_default_is_n_and_no_other_code_changes(self):
        self.check_script("Forgotten Magic Redone", "vmcmscript", "::keySGT_var", 49)

    def test_gimmick_global_and_mcm_agree(self):
        output = Plugin(build.HERE / "dist/mcm/Elder Souls - MCM Config Patch.esp")
        records = [row for row in output.records() if row.text(b"EDID") == "zRevKeyGimmickWeapon"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].type, "GLOB")
        self.assertEqual(records[0].fid & 0xFFFFFF, 0x15B1B)
        self.assertEqual(records[0].get(b"FNAM"), b"s")
        self.assertEqual(struct.unpack("<f", records[0].get(b"FLTV"))[0], 35)

    def test_shipped_sources_match_compiled_defaults(self):
        source = build.HERE / "dist/mcm/scripts/source"
        glen = (source / "revmcmscript.psc").read_text()
        self.assertIn("Int _GimmickKey = 35 ; H", glen)
        self.assertNotIn("_GimmickKey = 34", glen)
        self.assertIn("int property keySGT=49 Auto", (source / "vmcmscript.psc").read_text())


if __name__ == "__main__":
    unittest.main()
