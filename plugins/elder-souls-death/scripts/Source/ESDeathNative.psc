Scriptname ESDeathNative Hidden

Bool Function BeginDeathProtection() Global Native
Function EndDeathProtection() Global Native
Bool Function IsPlayerRagdollSettled() Global Native
Bool Function CanUseOwnedBed(ObjectReference bed) Global Native
ObjectReference Function LastActivatedBed(Float sleepStartTime) Global Native
Bool Function RevertPlayerTransformation() Global Native
Bool Function IsPlayerTransformationReverted() Global Native
Bool Function IsPlayerTransformationActive() Global Native
Bool Function PreparePlayerForMove(Bool force) Global Native
Bool Function FinishPlayerArrival() Global Native
Bool Function IsGoldOnKillEnabled() Global Native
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
Function RefreshEntryWarnings() Global Native
Function SetEntryShaderCandidate(Int candidate) Global Native
