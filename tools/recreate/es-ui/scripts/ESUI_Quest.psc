Scriptname ESUI_Quest extends Quest

Event OnInit()
    ESUI_Player playerAlias = GetAlias(0) as ESUI_Player
    playerAlias.Refresh()
EndEvent
