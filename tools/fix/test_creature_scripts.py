"""The creature script guards match the pinned sources and keep filled calls."""
from __future__ import annotations

import unittest

from creature_scripts import (
    DAEDRA_EDITS, GHOST_EDITS, NECRO_EDITS, SPRIGGAN_EDITS,
    load_sources, patch_daedra, patch_ghost, patch_necro, patch_spriggan,
)


class CreatureScriptGuards(unittest.TestCase):
    def test_spriggan_guards_optional_calls_only(self):
        spriggan, _ghost, _necro, _daedra = load_sources()
        patched = patch_spriggan(spriggan)
        for old, new in SPRIGGAN_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn('selfRef.PlaySubGraphAnimation( "KillFX" )', patched)
        self.assertEqual(patched.count("utility.wait(3.0)"), spriggan.count("utility.wait(3.0)"))

    def test_ghost_guard_keeps_both_filled_spells(self):
        _spriggan, ghost, _necro, _daedra = load_sources()
        patched = patch_ghost(ghost)
        for old, new in GHOST_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("SELF.addSpell(pGhostAbilityNew)", patched)
        self.assertIn("SELF.addSpell(pGhostResistsAbility)", patched)

    def test_necro_guard_keeps_filled_calls_and_player_check(self):
        _spriggan, _ghost, necro, _daedra = load_sources()
        patched = patch_necro(necro)
        for old, new in NECRO_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("If selfRef == Game.GetPlayer()", patched)
        self.assertIn("FXNecroSkeletonMultiEffect.play(selfRef, -1)", patched)
        self.assertIn("SkeletonNecroDeathFXS.play(selfRef)", patched)
        self.assertIn("selfRef.AttachAshPile(AshPileObject)", patched)
        self.assertIn("selfRef.SetAlpha (0.0)", patched)

    def test_daedra_guard_keeps_authored_death_path(self):
        _spriggan, _ghost, _necro, daedra = load_sources()
        patched = patch_daedra(daedra)
        for old, new in DAEDRA_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("SELF.addSpell(DLC2AbFXHMDaedraSpell)", patched)
        self.assertIn("IF(DLC2HMDaedraAshPile != none)", patched)
        self.assertIn("SELF.SetAlpha (0.0,True)", patched)
if __name__ == "__main__":
    unittest.main()
