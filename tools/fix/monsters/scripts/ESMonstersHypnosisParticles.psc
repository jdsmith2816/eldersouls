Scriptname ESMonstersHypnosisParticles extends ActiveMagicEffect

ShaderParticleGeometry Property PSGD Auto
Float Property FadeInTime = 1.0 Auto
Float Property FadeOutTime = 1.0 Auto

Bool finished = False

Event OnEffectStart(Actor akTarget, Actor akCaster)
    If !finished && PSGD != None
        PSGD.Apply(FadeInTime)
        If finished
            PSGD.Remove(FadeOutTime)
        EndIf
    EndIf
EndEvent

Event OnEffectFinish(Actor akTarget, Actor akCaster)
    finished = True
    If PSGD != None
        PSGD.Remove(FadeOutTime)
    EndIf
EndEvent
