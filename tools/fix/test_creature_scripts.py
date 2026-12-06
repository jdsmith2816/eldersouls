"""The creature script guards match the pinned sources and keep filled calls."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from creature_scripts import (
    ARNIMA_EDITS, DAEDRA_EDITS, DRAGON_EDITS, GHOST_EDITS, NECRO_EDITS, SOV_EDITS, SPRIGGAN_EDITS,
    base_winners, load_arnima, load_sources, patch_arnima, patch_daedra, patch_dragon, patch_ghost, patch_necro, patch_sovengarde, patch_spriggan,
)


class CreatureScriptGuards(unittest.TestCase):
    def test_spriggan_guards_optional_calls_only(self):
        spriggan, _ghost, _necro, _daedra, _dragon, _sov = load_sources()
        patched = patch_spriggan(spriggan)
        for old, new in SPRIGGAN_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn('selfRef.PlaySubGraphAnimation( "KillFX" )', patched)
        self.assertEqual(patched.count("utility.wait(3.0)"), spriggan.count("utility.wait(3.0)"))

    def test_ghost_guard_keeps_both_filled_spells(self):
        _spriggan, ghost, _necro, _daedra, _dragon, _sov = load_sources()
        patched = patch_ghost(ghost)
        for old, new in GHOST_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("SELF.addSpell(pGhostAbilityNew)", patched)
        self.assertIn("SELF.addSpell(pGhostResistsAbility)", patched)

    def test_necro_guard_keeps_filled_calls_and_player_check(self):
        _spriggan, _ghost, necro, _daedra, _dragon, _sov = load_sources()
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
        _spriggan, _ghost, _necro, daedra, _dragon, _sov = load_sources()
        patched = patch_daedra(daedra)
        for old, new in DAEDRA_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("SELF.addSpell(DLC2AbFXHMDaedraSpell)", patched)
        self.assertIn("IF(DLC2HMDaedraAshPile != none)", patched)
        self.assertIn("SELF.SetAlpha (0.0,True)", patched)

    def test_dragon_guard_skips_empty_quests_and_keeps_the_sequence(self):
        _spriggan, _ghost, _necro, _daedra, dragon, _sov = load_sources()
        patched = patch_dragon(dragon)
        for old, new in DRAGON_EDITS:
            self.assertIn(new, patched)
        self.assertIn("MQKillDragonS.ShouldMiraakAppear(Self as Actor)", patched)
        self.assertIn("MQKillDragonS.deathSequence(Self as Actor, None, True)", patched)
        self.assertIn("Function NoStalking()", patched)
        self.assertEqual(patched.count("Self.RegisterForSingleUpdateGameTime(0.5)"), 3)
        self.assertIn("If MQkillDragon == None\n      Return\n    EndIf", patched)

    def test_sovengarde_guard_keeps_the_filled_shader(self):
        _spriggan, _ghost, _necro, _daedra, _dragon, sov = load_sources()
        patched = patch_sovengarde(sov)
        for old, new in SOV_EDITS:
            self.assertNotIn(old, patched)
            self.assertIn(new, patched)
        self.assertIn("FXSovengardeGlowEffect.play(selfRef, -1)", patched)
        self.assertIn("SovengardeFXS.Play(selfRef)", patched)

    def test_arnima_guard_keeps_teleport_and_filled_effects(self):
        source = load_arnima()
        patched = patch_arnima(source)
        for old, new in ARNIMA_EDITS:
            self.assertIn(new, patched)
        for call in (
            "fadeOutFX.play(casterRef)", "fadeOutFX.stop(casterRef)",
            "mySound.play(casterref)", "TrailFX.Play(previousLoc, 0.5, teleportGoal)",
            "casterref.MoveTo(opponent, xPos, yPos, 0,True)",
            "caster.setGhost(FALSE)", "caster.startCombat(opponent as actor)",
        ):
            self.assertEqual(patched.count(call), source.count(call))
        self.assertEqual(patched.count("Utility.Wait(0.5)"), 2)

    def test_build_refuses_a_different_base_winner(self):
        self.assertEqual(base_winners()["dragonActorSCRIPT"]["mod"], "Fixed Dragon Stalking Fix")
        with patch("tools.recreate.death.scan.papyrus.code_sha256", return_value="changed"):
            with self.assertRaises(ValueError):
                base_winners()


if __name__ == "__main__":
    unittest.main()
