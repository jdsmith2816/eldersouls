"""GPU preference fixtures; a dict stands in for the registry."""
from pathlib import Path
import unittest

import creation_kit

BASE = Path(__file__).resolve().parent / "fixture"


class GpuPreferenceTests(unittest.TestCase):
    def test_pin_keeps_other_directx_settings(self):
        exe = Path(BASE, "MO2/Stock Game/CreationKit.exe")
        preferences = {str(exe): "GpuPreference=2;AutoHDREnable=1;"}
        creation_kit.set_gpu_preference(exe, 1, preferences)
        self.assertEqual(preferences, {str(exe): "GpuPreference=1;AutoHDREnable=1;"})
        creation_kit.set_gpu_preference(Path(BASE, "lanes/ck/Stock Game/CreationKit.exe"), 1, preferences)
        self.assertEqual(preferences[str(Path(BASE, "lanes/ck/Stock Game/CreationKit.exe"))], "GpuPreference=1;")

    def test_swap_exchanges_preferences_and_leaves_other_programs(self):
        a, b = Path(BASE, "MO2"), Path(BASE, "lanes/original")
        preferences = {str(a / "Stock Game/CreationKit.exe"): "GpuPreference=1;",
                       str(b / "Stock Game/SkyrimSE.exe"): "GpuPreference=2;",
                       str(Path(BASE, "MO2 - other/Game.exe")): "GpuPreference=0;",
                       "DirectXUserGlobalSettings": "SwapEffectUpgradeEnable=1;"}
        moved = creation_kit.move_gpu_preferences({a: b, b: a}, preferences)
        self.assertEqual(moved, sorted([str(b / "Stock Game/CreationKit.exe"), str(a / "Stock Game/SkyrimSE.exe")]))
        self.assertEqual(preferences, {str(b / "Stock Game/CreationKit.exe"): "GpuPreference=1;",
                                       str(a / "Stock Game/SkyrimSE.exe"): "GpuPreference=2;",
                                       str(Path(BASE, "MO2 - other/Game.exe")): "GpuPreference=0;",
                                       "DirectXUserGlobalSettings": "SwapEffectUpgradeEnable=1;"})

    def test_tests_never_open_the_real_registry(self):
        with self.assertRaisesRegex(RuntimeError, "ES_TESTING"):
            creation_kit.UserGpuPreferences()


if __name__ == "__main__":
    unittest.main()
