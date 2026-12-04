Scriptname ESMonstersNecrophageDeath extends Actor

Activator Property ingredientDrop Auto
Explosion Property ExplosionIllusionLight01 Auto

Event OnDying(Actor akKiller)
    ObjectReference deathFX = PlaceAtMe(ExplosionIllusionLight01, 1, False, False)
    deathFX.SetScale(0.3)
    PlaceAtMe(ingredientDrop, 1, False, False)
    Disable(False)
    Delete()
EndEvent
