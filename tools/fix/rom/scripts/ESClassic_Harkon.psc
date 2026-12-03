Scriptname ESClassic_Harkon extends ActiveMagicEffect

Float Property ROM_EffectDurationMax Auto
GlobalVariable Property ROM_DLC1_EssenceCounter_Global Auto
Int Property ROM_EssenceMax Auto
String Property ROM_EffectArchetype Auto
VisualEffect Property ROM_DLC1_LifeStealEffect_VFX Auto
Actor wielder

Event OnEffectStart(Actor akTarget, Actor akCaster)
    wielder = akCaster
    If ROM_EffectArchetype == "Release" && ROM_DLC1_EssenceCounter_Global.GetValue() > 0
        Float fraction = ROM_DLC1_EssenceCounter_Global.GetValue() / 100.0
        ROM_DLC1_LifeStealEffect_VFX.Play(wielder, ROM_EffectDurationMax)
        Float amount = wielder.GetActorValue("Health") / wielder.GetActorValuePercentage("Health") * fraction
        wielder.RestoreActorValue("Health", amount)
        amount = wielder.GetActorValue("Magicka") / wielder.GetActorValuePercentage("Magicka") * fraction
        wielder.RestoreActorValue("Magicka", amount)
        amount = wielder.GetActorValue("Stamina") / wielder.GetActorValuePercentage("Stamina") * fraction
        wielder.RestoreActorValue("Stamina", amount)
        ROM_DLC1_EssenceCounter_Global.SetValue(0)
    EndIf
EndEvent

Event OnDying(Actor akKiller)
    If ROM_EffectArchetype == "Essence" && ROM_DLC1_EssenceCounter_Global.GetValue() < ROM_EssenceMax
        While wielder.IsInKillmove()
            Utility.Wait(0.25)
        EndWhile
        ROM_DLC1_EssenceCounter_Global.Mod(5)
    EndIf
EndEvent
