Scriptname ElderSouls_Death_PlayerAliasScript extends ReferenceAlias

ElderSouls_DeathScript Property Controller Auto

Event OnPlayerLoadGame()
    Controller.RecoverAfterLoad()
EndEvent

Event OnEnterBleedout()
    Controller.BeginDeath()
EndEvent

Event OnLocationChange(Location akOldLoc, Location akNewLoc)
    Controller.ObserveDomain()
EndEvent


