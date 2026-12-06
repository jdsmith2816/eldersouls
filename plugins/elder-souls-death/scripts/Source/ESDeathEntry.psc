Scriptname ESDeathEntry Hidden

ElderSouls_DeathScript Function GetController() Global
	Return Game.GetFormFromFile(0x0DC56B, "Elder Souls - Death.esp") as ElderSouls_DeathScript
EndFunction

Bool Function Confirm(ObjectReference destination) Global
	ElderSouls_DeathScript controller = GetController()
	If controller == None || destination == None
		Debug.Trace("[Elder Souls Death] Entry allowed without a warning: controller or destination missing", 1)
		Return True
	EndIf
	Return controller.ConfirmScriptedEntry(destination)
EndFunction

Bool Function ConfirmStage(ObjectReference akTrigger, Quest akQuest, Int aiStage) Global
	ObjectReference destination = StageConfirmDestination(akTrigger, akQuest, aiStage)
	If !destination
		Return True
	EndIf
	Return Confirm(destination)
EndFunction

ObjectReference Function StageConfirmDestination(ObjectReference akTrigger, Quest akQuest, Int aiStage) Global Native

Function Notify(ObjectReference destination) Global
	ElderSouls_DeathScript controller = GetController()
	If controller != None && destination != None
		controller.NotifyScriptedEntry(destination)
	EndIf
EndFunction

Function SetRecoverySuspended(Quest akOwner, Bool suspended) Global
	ElderSouls_DeathScript controller = GetController()
	If controller != None && controller.IsInitialized()
		controller.SetRecoverySuspended(akOwner, suspended)
	EndIf
EndFunction

Bool Function IsRecoverySuspended(Quest akOwner) Global
	ElderSouls_DeathScript controller = GetController()
	Return controller != None && controller.IsInitialized() && controller.IsRecoverySuspended(akOwner)
EndFunction
