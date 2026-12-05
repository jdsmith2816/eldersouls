Scriptname ElderSouls_Death_KillTrackerScript extends Quest

Actor Property PlayerRef Auto
Faction Property ChickenFaction Auto
Faction Property HunterPreyFaction Auto
Faction Property SkeeverFaction Auto
MiscObject Property Gold001 Auto

Event OnStoryKillActor(ObjectReference victim, ObjectReference killer, Location akLocation, Int crimeStatus, Int relStatus)
    If !ESDeathNative.IsGoldOnKillEnabled()
        Stop()
        Return
    EndIf
    Actor enemy = victim as Actor
    If !enemy
        Debug.Trace("[Elder Souls Death] KILL rejected invalid victim=" + victim, 1)
        Stop()
        Return
    EndIf
    If ESDeathNative.IsIgnoredKillTarget(enemy)
        Debug.Trace("[Elder Souls Death] KILL ignored victim=" + victim)
        Stop()
        Return
    EndIf
    Int level = enemy.GetLevel()
    Int goldToAdd = 110 + 10 * level
    If enemy.IsInFaction(SkeeverFaction) && enemy.GetFactionRank(SkeeverFaction) >= 0
        goldToAdd = (goldToAdd * 0.25) as Int
    EndIf
    If enemy.IsInFaction(ChickenFaction) && enemy.GetFactionRank(ChickenFaction) >= 0
        goldToAdd = 10
    EndIf
    If enemy.IsInFaction(HunterPreyFaction) && enemy.GetFactionRank(HunterPreyFaction) >= 0
        goldToAdd = 10
    EndIf
    PlayerRef.AddItem(Gold001, goldToAdd, false)
    Debug.Trace("[Elder Souls Death] KILL victim=" + victim + " killer=" + killer + " level=" + level + " gold=" + goldToAdd)
    Stop()
EndEvent
