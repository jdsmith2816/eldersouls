Scriptname ESUI_Player extends ReferenceAlias

float[] lastMaxima
bool forceSend = true

Event OnInit()
    Refresh()
EndEvent

Event OnPlayerLoadGame()
    Refresh()
EndEvent

Event OnMenuOpen(string menuName)
    forceSend = true
EndEvent

Function Refresh()
    UnregisterForUpdate()
    RegisterForMenu("HUD Menu")
    forceSend = true
    lastMaxima = new float[3]
    RegisterForSingleUpdate(0.1)
EndFunction

Event OnUpdate()
    if UI.GetBool("HUD Menu", "_root.HUDMovieBaseInstance.ESUIReady")
        Actor player = GetActorReference()
        float health = player.GetActorValueMax("Health")
        float magicka = player.GetActorValueMax("Magicka")
        float stamina = player.GetActorValueMax("Stamina")
        if forceSend || health != lastMaxima[0] || magicka != lastMaxima[1] || stamina != lastMaxima[2]
            lastMaxima[0] = health
            lastMaxima[1] = magicka
            lastMaxima[2] = stamina
            UI.InvokeFloatA("HUD Menu", "_root.HUDMovieBaseInstance.SetESUIMaxima", lastMaxima)
            forceSend = false
        endif
    else
        forceSend = true
    endif
    RegisterForSingleUpdate(0.5)
EndEvent
