Scriptname ESMonsterSweepPlayer extends ReferenceAlias

Event OnHit(ObjectReference aggressor, Form source, Projectile projectileSource, Bool powerAttack, Bool sneakAttack, Bool bashAttack, Bool hitBlocked)
    (GetOwningQuest() as ESMonsterSweep).RecordHit(aggressor)
EndEvent
