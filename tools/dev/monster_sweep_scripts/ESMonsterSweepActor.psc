Scriptname ESMonsterSweepActor extends ReferenceAlias

Event OnSpellCast(Form source)
    (GetOwningQuest() as ESMonsterSweep).RecordCast(GetID() - 1, source)
EndEvent
