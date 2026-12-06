"""Check the two AllGUD compatibility repairs without storing upstream scripts."""
import hashlib
import unittest
from unittest.mock import patch

from allgud_scripts import PINS, patch_script


class ScriptRepairTests(unittest.TestCase):
    def patched(self, name, text):
        source = text.encode("utf-8")
        with patch.dict(PINS, {name: hashlib.sha256(source).hexdigest()}):
            return patch_script(name, source).decode("utf-8")

    def test_alternate_models_use_biped_container_and_one_mesh_prefix(self):
        source = (
            "\ufeff  model := GetEditValue(modl);\r\n"
            "GenerateAlternateMesh(ArmorAddon, 'Male world model\\MOD2', 'Male world model\\MO2S', false);\r\n"
            "RemoveElement(newElement, 'Female world model\\MO3T');\r\n"
            "RemoveElement(newElement, 'Female world model\\MO3S');\r\n"
            "RemoveElement(newElement, 'Female world model\\MOD3');\r\n"
            "Nif.LoadFromResource('meshes\\'+model);\r\n"
        )
        result = self.patched("AllGUD AlternateTextureModelsplosion.pas", source)
        self.assertIn("Pos('meshes\\', LowerCase(model)) = 1", result)
        self.assertIn("Delete(model, 1, 7);\r\n", result)
        self.assertIn("'Male Biped Model\\MO2S'", result)
        self.assertIn("Nif.LoadFromResource('meshes\\'+model);", result)
        self.assertIn("RemoveElement(newElement, 'Female Biped Model\\MO3S');", result)
        self.assertTrue(result.startswith("\ufeff"))
        self.assertNotIn("\n", result.replace("\r\n", ""))

    def test_weapon_normalization_removes_only_leading_prefix(self):
        lines = [
            "recAA, 'Male world model\\MOD2'", "recAA, 'Male world model\\MO2S'",
            "rec, 'Male world model\\MOD2'",
            "s := StringReplace(lowercase(s), 'meshes\\', '', rfIgnoreCase);",
            "s := StringReplace(lowercase(s), 'meshes\\', '', rfIgnoreCase);",
            "sAA := StringReplace(lowercase(sAA), 'meshes\\', '', rfIgnoreCase);",
        ]
        result = self.patched("AllGUD Weapon Mesh Generator.pas", "\n".join(lines))
        self.assertEqual(result.count("Delete(s, 1, 7);"), 2)
        self.assertIn("Delete(sAA, 1, 7);", result)
        self.assertIn("recAA, 'Male Biped Model\\MOD2'", result)
        self.assertIn("rec, 'Male world model\\MOD2'", result)
        self.assertNotIn("StringReplace", result)

    def test_changed_input_is_rejected(self):
        for name in PINS:
            with self.assertRaisesRegex(ValueError, "Changed AllGUD input"):
                patch_script(name, b"changed")

    def test_changed_patch_sites_are_rejected(self):
        for name in PINS:
            with self.assertRaisesRegex(ValueError, "patch site"):
                self.patched(name, "different sites")


if __name__ == "__main__":
    unittest.main()
