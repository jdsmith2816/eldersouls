Scriptname ESClassic_Charm extends ActiveMagicEffect

Float Property ROM_WaitBeforeCheck Auto
Float Property ROM_WaitBeforeRestart Auto
Message Property ROM_DA03_CharmFailure_Message Auto
Quest Property ROM_DA03_ClavicusVileCharm_Quest Auto

Event OnEffectStart(Actor akTarget, Actor akCaster)
    If ROM_DA03_ClavicusVileCharm_Quest.IsRunning()
        ROM_DA03_ClavicusVileCharm_Quest.Stop()
    EndIf
    While ROM_DA03_ClavicusVileCharm_Quest.IsStopping()
        Utility.Wait(ROM_WaitBeforeRestart)
    EndWhile
    ROM_DA03_ClavicusVileCharm_Quest.Start()
    Utility.Wait(ROM_WaitBeforeCheck)
    If !ROM_DA03_ClavicusVileCharm_Quest.IsRunning()
        ROM_DA03_CharmFailure_Message.Show()
    EndIf
EndEvent

Event OnEffectFinish(Actor akTarget, Actor akCaster)
    If ROM_DA03_ClavicusVileCharm_Quest.IsRunning()
        ROM_DA03_ClavicusVileCharm_Quest.Stop()
    EndIf
EndEvent
