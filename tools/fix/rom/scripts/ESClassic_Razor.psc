Scriptname ESClassic_Razor extends ActiveMagicEffect

Actor Property PlayerRef Auto
Faction Property pDA07MehrunesRazorImmuneFaction Auto
GlobalVariable Property ROM_DA07_ChancePct_Global Auto
GlobalVariable Property ROM_DA07_SoulTotal_Global Auto
Message Property ROM_DA07_Razor_Message_01 Auto
Message Property ROM_DA07_Razor_Message_02 Auto

Event OnEffectStart(Actor akTarget, Actor akCaster)
    If akTarget.IsInFaction(pDA07MehrunesRazorImmuneFaction)
        Return
    EndIf
    If Utility.RandomInt(1, 100) > ROM_DA07_ChancePct_Global.GetValue()
        Return
    EndIf
    If akTarget.GetActorValue("Health") > 1000
        akTarget.DamageActorValue("Health", 1000)
        Return
    EndIf
    Float soulsBeforeKill = ROM_DA07_SoulTotal_Global.GetValue()
    akTarget.Kill(akCaster)
    ROM_DA07_SoulTotal_Global.Mod(1)
    If akCaster == PlayerRef
        If soulsBeforeKill <= 1
            ROM_DA07_Razor_Message_01.Show()
        Else
            ROM_DA07_Razor_Message_02.Show(soulsBeforeKill)
        EndIf
    EndIf
EndEvent
