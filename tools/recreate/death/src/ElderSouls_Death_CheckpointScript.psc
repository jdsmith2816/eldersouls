Scriptname ElderSouls_Death_CheckpointScript extends ObjectReference

ElderSouls_DeathScript Property Controller Auto

Event OnActivate(ObjectReference akActionRef)
    Controller.EarnCheckpoint(self, akActionRef)
EndEvent
