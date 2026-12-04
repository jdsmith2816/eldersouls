Scriptname ESMonstersSummonEffect extends ActiveMagicEffect

Int Property numToPlace Auto
ActorBase Property wolf Auto

; The priest's mihailLONreanimate gives these effects no duration, so each effect has ended and been unbound
; before OnEffectStart runs. The summons therefore live for the 20 seconds that the author's mihailLONhowl
; gives the same effects, checked every 0.25 seconds, and go early when the caster dies, is disabled or
; unloads. No native function is ever called on the effect itself.
Event OnEffectStart(Actor akTarget, Actor akCaster)
    ObjectReference[] summons = new ObjectReference[3]
    Int placed = 0
    While placed < numToPlace && placed < summons.Length && OwnerPresent(akCaster)
        summons[placed] = akCaster.PlaceAtMe(wolf, 1, False, False)
        placed += 1
    EndWhile
    Float waited = 0.0
    While waited < 20.0 && OwnerPresent(akCaster)
        Utility.Wait(0.25)
        waited += 0.25
    EndWhile
    While placed > 0
        placed -= 1
        summons[placed].DisableNoWait()
        summons[placed].Delete()
    EndWhile
EndEvent

Bool Function OwnerPresent(Actor owner) Global
    Return owner != None && !owner.IsDead() && !owner.IsDisabled() && owner.Is3DLoaded()
EndFunction
