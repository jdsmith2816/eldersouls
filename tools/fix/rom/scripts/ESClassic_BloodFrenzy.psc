Scriptname ESClassic_BloodFrenzy extends ActiveMagicEffect

Float Property ROM_UpdateRate Auto
GlobalVariable Property ROM_DA03_RandomAttackToggle_Global Auto
Actor wielder

Event OnEffectStart(Actor akTarget, Actor akCaster)
    wielder = akCaster
    If ROM_DA03_RandomAttackToggle_Global.GetValue() == 1
        RegisterForSingleUpdate(ROM_UpdateRate)
    EndIf
EndEvent

Event OnUpdate()
    If !wielder.IsWeaponDrawn()
        Debug.SendAnimationEvent(wielder, "WeapEquip")
    EndIf
    If wielder.IsOnMount()
        If Utility.RandomInt(1, 100) <= 25
            Debug.SendAnimationEvent(wielder, "attackStart_MC_1HMRight")
        EndIf
    ElseIf Utility.RandomInt(1, 100) <= 25
        Debug.SendAnimationEvent(wielder, "attackStart")
    ElseIf Utility.RandomInt(1, 100) <= 10
        Debug.SendAnimationEvent(wielder, "attackPowerStartInPlace")
    EndIf
    RegisterForSingleUpdate(ROM_UpdateRate)
EndEvent

Event OnEffectFinish(Actor akTarget, Actor akCaster)
    UnregisterForUpdate()
EndEvent
