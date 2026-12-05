Scriptname ESUI_Player extends ReferenceAlias

MiscObject Property Gold001 Auto

bool goldPending = true
bool beastPending = true
bool startupPending = true
bool startupLogFailed = false
string startupLog = "Data/SKSE/Plugins/ElderSoulsUI-startup-notifications.log"
Race werewolfRace
Race werebearRace
Race vampireLordRace
float[] lastMaxima
bool forceSend = true

Event OnInit()
    Refresh()
EndEvent

Event OnPlayerLoadGame()
    Refresh()
EndEvent

Event OnMenuOpen(string menuName)
    if menuName == "Loading Menu"
        if UI.GetBool("HUD Menu", "_root.HUDMovieBaseInstance.ESUIReady")
            UI.InvokeBool("HUD Menu", "_root.HUDMovieBaseInstance.BeginESUIStartup", true)
        endif
        startupPending = true
        return
    endif
    forceSend = true
    PushGold()
    PushBeastForm()
EndEvent

Event OnMenuClose(string menuName)
    if menuName == "Loading Menu"
        UI.Invoke("HUD Menu", "_root.HUDMovieBaseInstance.SetESUIStartupLoaded")
    endif
EndEvent

Event OnHeldNotification(string eventName, string heldText, float heldMs, Form sender)
    Debug.Trace("[Elder Souls - UI] Held startup notification: " + heldText)
    if !MiscUtil.WriteToFile(startupLog, "[" + (heldMs as int) + " ms] " + heldText + "\n", true, false) && !startupLogFailed
        startupLogFailed = true
        Debug.Notification("Elder Souls - Could not write the startup notification log")
    endif
EndEvent

Function Refresh()
    UnregisterForUpdate()
    RegisterForMenu("HUD Menu")
    RegisterForMenu("Loading Menu")
    RegisterForModEvent("ESUI_HeldNotification", "OnHeldNotification")
    startupPending = true
    forceSend = true
    AddInventoryEventFilter(Gold001)
    goldPending = true
    werewolfRace = Game.GetFormFromFile(0x000CDD84, "Skyrim.esm") as Race
    werebearRace = Game.GetFormFromFile(0x0001E17B, "Dragonborn.esm") as Race
    vampireLordRace = Game.GetFormFromFile(0x0000283A, "Dawnguard.esm") as Race
    beastPending = true
    lastMaxima = new float[3]
    RegisterForSingleUpdate(0.1)
EndFunction

Event OnUpdate()
    if GetActorReference() == None
        return
    endif
    if UI.GetBool("HUD Menu", "_root.HUDMovieBaseInstance.ESUIReady")
        if startupPending && !UI.IsMenuOpen("Loading Menu")
            startupLogFailed = !MiscUtil.WriteToFile(startupLog, "Elder Souls startup notifications; [ms] is the time after loading ended, negative while loading\n", false, false)
            if startupLogFailed
                Debug.Notification("Elder Souls - Could not create the startup notification log")
            endif
            UI.InvokeBool("HUD Menu", "_root.HUDMovieBaseInstance.BeginESUIStartup", false)
            UI.Invoke("HUD Menu", "_root.HUDMovieBaseInstance.SetESUIStartupLoaded")
            UI.Invoke("HUD Menu", "_root.HUDMovieBaseInstance.SetESUILoggerReady")
            startupPending = false
        endif
        if goldPending
            PushGold()
        endif
        if beastPending
            PushBeastForm()
        endif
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

Function PushGold()
    if GetActorReference() == None
        return
    endif
    if UI.GetBool("HUD Menu", "_root.HUDMovieBaseInstance.ESUIReady")
        UI.InvokeInt("HUD Menu", "_root.HUDMovieBaseInstance.SetESUIGold", GetActorReference().GetItemCount(Gold001))
        goldPending = false
    else
        goldPending = true
    endif
EndFunction

Event OnItemAdded(Form baseItem, int count, ObjectReference item, ObjectReference source)
    PushGold()
EndEvent

Event OnItemRemoved(Form baseItem, int count, ObjectReference item, ObjectReference destination)
    PushGold()
EndEvent

Function PushBeastForm()
    if GetActorReference() == None
        return
    endif
    if UI.GetBool("HUD Menu", "_root.HUDMovieBaseInstance.ESUIReady")
        Race playerRace = GetActorReference().GetRace()
        bool beast = playerRace == werewolfRace || playerRace == werebearRace || playerRace == vampireLordRace
        UI.InvokeBool("HUD Menu", "_root.HUDMovieBaseInstance.SetESUIBeastForm", beast)
        beastPending = false
    else
        beastPending = true
    endif
EndFunction

Event OnRaceSwitchComplete()
    PushBeastForm()
EndEvent
