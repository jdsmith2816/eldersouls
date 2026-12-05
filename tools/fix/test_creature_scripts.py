"""The creature script guards match the pinned sources and keep filled calls."""
from __future__ import annotations

import unittest

from creature_scripts import GHOST_EDITS, SPRIGGAN_EDITS, load_sources, patch_ghost, patch_spriggan


class CreatureScriptGuards(unittest.TestCase):
    def test_spriggan_guards_optional_calls_only(self):
        spriggan, _ghost = load_sources()
        patched = patch_spriggan(spriggan)
        for old, new in SPRIGGAN_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn('selfRef.PlaySubGraphAnimation( "KillFX" )', patched)
        self.assertEqual(patched.count("utility.wait(3.0)"), spriggan.count("utility.wait(3.0)"))

    def test_ghost_guard_keeps_both_filled_spells(self):
        _spriggan, ghost = load_sources()
        patched = patch_ghost(ghost)
        for old, new in GHOST_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("SELF.addSpell(pGhostAbilityNew)", patched)
        self.assertIn("SELF.addSpell(pGhostResistsAbility)", patched)


if __name__ == "__main__":
    unittest.main()
