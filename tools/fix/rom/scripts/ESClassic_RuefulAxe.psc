Scriptname ESClassic_RuefulAxe extends ActiveMagicEffect

Float Property ROM_UpdateRate Auto
ImageSpaceModifier Property ROM_DA03_Frenzy_Imod Auto
MagicEffect Property ROM_DA03_FortifyAttackDamage_Effect_Proc Auto
Message Property ROM_DA03_Frenzy_Message_Self Auto
Sound Property ROM_DA03_Frenzy_Marker Auto
Spell Property ROM_DA03_Frenzy_Spell_ProcNeg Auto
Spell Property ROM_DA03_FortifyAttackDamage_Spell_Proc Auto
Weapon Property DA03RuefulAxe Auto

Actor victim
Actor wielder

Event OnEffectStart(Actor akTarget, Actor akCaster)
    victim = akTarget
    wielder = akCaster
    RegisterForSingleUpdate(ROM_UpdateRate)
EndEvent

Event OnUpdate()
    If !victim.IsDead()
        RegisterForSingleUpdate(ROM_UpdateRate)
        Return
    EndIf
    If wielder.GetEquippedWeapon() != DA03RuefulAxe
        Return
    EndIf
    If wielder == Game.GetPlayer()
        If !wielder.HasMagicEffect(ROM_DA03_FortifyAttackDamage_Effect_Proc)
            ROM_DA03_Frenzy_Marker.Play(wielder)
            ROM_DA03_Frenzy_Message_Self.Show()
            ROM_DA03_Frenzy_Imod.Apply()
        EndIf
    Else
        wielder.DoCombatSpellApply(ROM_DA03_Frenzy_Spell_ProcNeg, wielder)
    EndIf
    wielder.RestoreActorValue("Stamina", wielder.GetBaseActorValue("Stamina") * 0.5)
    wielder.DoCombatSpellApply(ROM_DA03_FortifyAttackDamage_Spell_Proc, wielder)
EndEvent
