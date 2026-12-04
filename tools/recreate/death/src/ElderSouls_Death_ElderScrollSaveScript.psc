Scriptname ElderSouls_Death_ElderScrollSaveScript extends ObjectReference

Actor Property PlayerRef Auto
Armor Property ElderScrollHandAttachArmor Auto
Idle Property IdleReadElderScroll Auto
Idle Property IdleStop Auto
ImageSpaceModifier Property FXReadScrollsBlindImod Auto
ObjectReference Property ElderSouls_Death_ElderScroll Auto
ObjectReference Property ElderSouls_Death_SaveMarker Auto
Sound Property OBJElderScrollBlindIn2D Auto
Sound Property OBJElderScrollBlindOut2D Auto
VisualEffect Property FXReadElderScrollEffect Auto
ElderSouls_DeathScript Property Controller Auto

Bool reading = false
Bool presenting = false
Int generation = 0
Bool menuOwned = false
Bool activateOwned = false

; The scroll stays in the inventory, and no save is attempted, in combat, in the air, or while another script blocks saving.
Bool Function Refused()
    String reason
    If PlayerRef.IsInCombat()
        reason = "The Elder Scroll cannot be read in combat"
    ElseIf PlayerRef.GetAnimationVariableBool("bInJumpState")
        reason = "The Elder Scroll cannot be read in the air"
    ElseIf ESDeathNative.IsWaitingBlocked()
        reason = "The Elder Scroll cannot be read while saving is disabled"
    Else
        Return false
    EndIf
    Debug.Notification(reason)
    Return true
EndFunction

Event OnRead()
    If reading || Controller.RespawnPhase != 0 || Refused()
        Return
    EndIf
    reading = true
    generation += 1
    Int token = generation
    menuOwned = Game.IsMenuControlsEnabled()
    activateOwned = Game.IsActivateControlsEnabled()
    Game.DisablePlayerControls(false, false, false, false, false, menuOwned, activateOwned, false)
    presenting = true
    PlayerRef.EquipItem(ElderScrollHandAttachArmor, false, true)
    PlayerRef.PlayIdle(IdleReadElderScroll)
    Utility.Wait(1.05)
    If token != generation
        Return
    EndIf
    OBJElderScrollBlindIn2D.Play(PlayerRef)
    FXReadElderScrollEffect.Play(PlayerRef, 8.1)
    FXReadScrollsBlindImod.Apply()
    Utility.Wait(3.5)
    If token != generation
        Return
    EndIf
    StopPresenting()
    OBJElderScrollBlindOut2D.Play(PlayerRef)
    If Refused()
        reading = false
        Return
    EndIf
    ; Reading stays set through the save, so the scroll cannot start a second save.
    Int saved = Controller.SaveTheGame(2)
    If saved < 0
        Return
    EndIf
    If token == generation
        reading = false
        FinishSave(saved > 0)
    ElseIf saved > 0
        FinishSave(true)
    EndIf
EndEvent

; A written save consumes the scroll. Without one the scroll stays.
Function FinishSave(Bool written)
    If written
        Withdraw()
        Debug.Notification("The Elder Scroll has disappeared...")
    Else
        Debug.Notification("The game could not be saved")
    EndIf
EndFunction

Function Withdraw()
    ElderSouls_Death_ElderScroll.MoveTo(ElderSouls_Death_SaveMarker)
EndFunction

Function CancelRead()
    generation += 1
    If !reading
        Return
    EndIf
    reading = false
    StopPresenting()
EndFunction

Function StopPresenting()
    If !presenting
        Return
    EndIf
    presenting = false
    PlayerRef.PlayIdle(IdleStop)
    PlayerRef.UnequipItem(ElderScrollHandAttachArmor, false, true)
    FXReadElderScrollEffect.Stop(PlayerRef)
    FXReadScrollsBlindImod.Remove()
    Game.EnablePlayerControls(false, false, false, false, false, menuOwned, activateOwned, false)
    menuOwned = false
    activateOwned = false
EndFunction
