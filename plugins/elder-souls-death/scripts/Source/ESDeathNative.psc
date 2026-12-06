Scriptname ESDeathNative Hidden

Bool Function BeginDeathProtection() Global Native
Function EndDeathProtection() Global Native
Function SetDeathArmed(Bool armed) Global Native
Bool Function IsDeathPending() Global Native
Bool Function WasDeathStateDiscarded() Global Native
Function DeliverVanillaDeath(Int expectedLoadGeneration) Global Native
Int Function SetDeathLayer(String layer, Float alpha, Float seconds) Global Native
Bool Function IsDeathLayerDisplayed(Int request) Global Native
Function ClearDeathPresentation() Global Native
Bool Function IsPlayerRagdollSettled() Global Native
Bool Function CanUseOwnedBed(ObjectReference bed) Global Native
ObjectReference Function LastActivatedBed(Float sleepStartTime) Global Native
Bool Function RevertPlayerTransformation() Global Native
Bool Function IsPlayerTransformationReverted() Global Native
Bool Function IsPlayerTransformationActive() Global Native
Bool Function PreparePlayerForMove(Bool force) Global Native
Bool Function FinishPlayerArrival() Global Native
Bool Function RequestZeroForceGetUp() Global Native
Float Function RecoverySeconds() Global Native
String Function SaveGateSample() Global Native
Bool Function IsGoldOnKillEnabled() Global Native
Bool Function IsIgnoredKillTarget(Actor target) Global Native
Bool Function IsSkillTrainingEnabled() Global Native
Bool Function IsGraveGoldEnabled() Global Native
Bool Function IsSaveRestricted() Global Native
Bool Function IsSavingBlocked() Global Native
Bool Function IsWaitingBlocked() Global Native
Function SetSavingBlocked(Bool blocked) Global Native
Int Function SaveCount() Global Native
Int Function LoadGeneration() Global Native
Bool Function IsWorldFastTravelBlocked(WorldSpace world) Global Native
Int[] Function DomainsAt(ObjectReference place) Global Native
Form Function FormAt(FormList list, Int index) Global Native
Bool Function IsReferenceAvailable(ObjectReference reference) Global Native
Bool Function CompleteEntryConfirmation(Int request, Bool enter) Global Native
Function ContinueEntryConfirmation(Int request) Global Native
Bool Function IsEntryRequestPending(Int request) Global Native
Bool Function ClaimEntryPrompt(Int request) Global Native
Function RefreshEntryWarnings() Global Native
Bool Function IsStartBlocked() Global Native
Function SetEntryShaderCandidate(Int candidate) Global Native
Bool Function PolicyDomainBlocked(Int domain) Global Native
Bool Function PolicyReleased(Int domain) Global Native
Bool Function PolicyQuestRecovery(Int domain) Global Native
Bool Function PolicyAliasOwns(Quest quest, Int aliasId) Global Native
Bool Function PolicyStageDone(Quest quest, Int stage) Global Native
Bool Function PolicyQuestRunning(Quest quest) Global Native
String Function PolicyDomainKey(Int domain) Global Native
Int Function PolicyDomainCount() Global Native
Bool Function IsUnsafeCell(Cell cell) Global Native
Bool Function IsDungeonLocation(Location location) Global Native
