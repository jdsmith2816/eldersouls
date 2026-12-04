Scriptname ElderSouls_Death_DeathMarkerScript extends ObjectReference

ElderSouls_DeathScript Property ElderSouls_Death Auto

Event OnActivate(ObjectReference akActionRef)
    ElderSouls_Death.RecoverGold(akActionRef)
EndEvent
