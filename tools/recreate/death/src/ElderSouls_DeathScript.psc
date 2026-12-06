Scriptname ElderSouls_DeathScript extends Quest

Activator Property ElderSouls_Death_DeathMarkerActivator Auto
Actor Property PlayerRef Auto
Book Property ElderSouls_Death_ElderScroll Auto
GlobalVariable Property ElderSouls_Death_PlayerGold Auto
MiscObject Property Gold001 Auto
ObjectReference Property DeathMarker Auto
ObjectReference Property PlayerMarker Auto
ObjectReference Property GraveLightRef Auto
Float Property GraveLightX Auto
Float Property GraveLightY Auto
Float Property GraveLightZ Auto
ObjectReference Property SafeGroundRef Auto
ObjectReference Property TeleportMarker Auto
Quest Property ARTHLALCharGenQuest Auto
Quest Property MQ101 Auto
ReferenceAlias Property ElderSouls_Death_ElderScrollAlias Auto
ReferenceAlias Property GraveAlias Auto
Spell Property CalmSpell Auto
Spell Property CureSpell Auto
Static Property XMarkerElderSoulsDeathRespawn Auto
VisualEffect Property DeathScreen Auto
ImageSpaceModifier Property BlackHold Auto
ImageSpaceModifier Property FadeOut Auto
ImageSpaceModifier Property FadeIn Auto
ObjectReference Property CaptureRef Auto
FormList Property WarnedLocations Auto
Keyword Property LocTypeJail Auto
Message Property NoRespawnWarning Auto
Keyword Property LocTypePlayerHouse Auto
ElderSouls_Death_RealmPolicy Property RealmPolicy Auto
ObjectReference Property InitialCheckpointRef Auto
Message Property EntryWarning Auto

Bool initialized = false
Int deathOwnerVersion = 0
Bool Property GraveActive = false Auto Hidden
Int Property RespawnPhase = 0 Auto Hidden
Int generation = 0
Bool[] controls
Bool idleControlsKnown = false
Bool restoreMovement = false
Bool restoreFighting = false
Bool restoreCamSwitch = false
Bool restoreLooking = false
Bool restoreSneaking = false
Bool restoreMenu = false
Bool restoreActivate = false
Bool restoreJournal = false
Bool transitionOwned = false
Bool noBleedoutRecoveryBeforeDeath = false
Bool trainingOpen = false
Int trainingSession = 0
ObjectReference sleepBed
Bool sleepWasOwned = false
Bool safeGroundKnown = false
Int scrollTicks = 0
Bool firstCheckpointPending = false
Bool restricted = false
Int pendingSave = 0
Bool saveRequested = false
Bool trainingPending = false
Bool reopenTraining = false
String[] skills
Float deathX
Float deathY
Float deathZ
ObjectReference checkpointSource
Int checkpointKind = -1
String checkpointDomain = ""
String[] domainStack
ObjectReference[] sourceStack
Int[] kindStack
String[] sourceDomainStack
Int domainDepth = 0
Bool observingDomain = false
Int sleepStarts = 0
Int sleepStops = 0
Bool lastSleepInterrupted = false
Bool deathPending = false
Bool entryPromptOpen = false
Bool warningLocation = false
Form[] acceptedTokens
Cell[] acceptedCells
Float[] acceptedTimes
Int capturedGold = 0
Int recoveryAbort = 0
Float respawnDeadline

Event OnInit()
    RegisterForSingleUpdate(5.0)
EndEvent

Event OnUpdate()
    If !initialized
        ; A loaded start pack blocks initialization while one of its gates is active. With none, wait until MQ101 completes.
        If ESDeathNative.IsStartBlocked()
            RegisterForSingleUpdate(5.0)
            Return
        EndIf
        Initialize()
    EndIf
    MigrateDeathOwner()
    If recoveryAbort != 0
        ContinueAbort()
        Return
    EndIf
    If RespawnPhase == 0 && ESDeathNative.IsDeathPending()
        BeginDeath()
        RegisterForSingleUpdate(2.0)
        Return
    EndIf
    If restricted && !saveRequested && !ESDeathNative.IsSavingBlocked()
        ESDeathNative.SetSavingBlocked(true)
    EndIf
    If reopenTraining && RespawnPhase == 0
        reopenTraining = false
        ShowTrainingPanel()
    EndIf
    If RespawnPhase == 0
        RememberIdleControls()
        ObserveDomain()
        ESDeathNative.RefreshEntryWarnings()
    EndIf
    If RespawnPhase == 0 && PlayerRef.GetActorValue("Health") > 0 && !PlayerRef.IsOnMount() && !PO3_SKSEFunctions.IsActorInWater(PlayerRef) && !PlayerRef.GetAnimationVariableBool("bInJumpState") && PO3_SKSEFunctions.GetActorKnockState(PlayerRef) == 0 && !PlayerRef.IsFlying()
        SafeGroundRef.MoveTo(PlayerRef)
        safeGroundKnown = true
        If firstCheckpointPending && !PlayerRef.IsInCombat() && RealmPolicy.DomainAt(PlayerRef) < 0 && ClaimFirstCheckpoint()
            SaveTheGame(1)
        EndIf
    EndIf
    scrollTicks += 1
    If scrollTicks >= 450
        scrollTicks = 0
        ReturnScroll()
    EndIf
    RegisterForSingleUpdate(2.0)
EndEvent

Function Initialize()
    initialized = true
    skills = new String[18]
    skills[0] = "OneHanded"
    skills[1] = "TwoHanded"
    skills[2] = "Marksman"
    skills[3] = "Block"
    skills[4] = "Smithing"
    skills[5] = "HeavyArmor"
    skills[6] = "LightArmor"
    skills[7] = "Pickpocket"
    skills[8] = "Lockpicking"
    skills[9] = "Sneak"
    skills[10] = "Alchemy"
    skills[11] = "Speechcraft"
    skills[12] = "Alteration"
    skills[13] = "Conjuration"
    skills[14] = "Destruction"
    skills[15] = "Illusion"
    skills[16] = "Restoration"
    skills[17] = "Enchanting"
    controls = new Bool[8]
    PlayerMarker = PlayerRef.PlaceAtMe(XMarkerElderSoulsDeathRespawn, 1, true, false)
    DeathMarker = PlayerRef.PlaceAtMe(ElderSouls_Death_DeathMarkerActivator, 1, true, true)
    EnsureDomainStack()
    firstCheckpointPending = !ClaimFirstCheckpoint()
    RegisterForSleep()
    RegisterForMenu("CustomMenu")
    deathOwnerVersion = 1
    ESDeathNative.SetDeathArmed(true)
    ApplySaveRule()
    SaveTheGame(1)
EndFunction

; The start position is the first respawn point when it is safe and outside a dungeon-type location. Otherwise the first
; safe, idle spot the player reaches outside every realm domain and dungeon is, so a jail start in Cidhna Mine never
; respawns inside the mine and a start in a bandit camp or a cave never respawns among its hostiles. The dungeon test is
; the one that rejects dungeon beds and applies to this claim only.
Bool Function ClaimFirstCheckpoint()
    If IsUnsafePlace(PlayerRef) || IsDungeonBed(PlayerRef) || FastTravelVetoed()
        Return false
    EndIf
    firstCheckpointPending = false
    InitialCheckpointRef.MoveTo(PlayerRef)
    If !checkpointSource
        checkpointSource = InitialCheckpointRef
        checkpointKind = 0
        checkpointDomain = RealmPolicy.DomainKey(RealmPolicy.DomainAt(InitialCheckpointRef))
        PlayerMarker.MoveTo(InitialCheckpointRef)
        PO3_SKSEFunctions.MoveToNearestNavmeshLocation(PlayerMarker)
    EndIf
    Return true
EndFunction

Bool Function IsDungeonBed(ObjectReference bed)
    Location loc = bed.GetCurrentLocation()
    If !loc || loc.HasKeyword(LocTypePlayerHouse)
        Return false
    EndIf
    Return ESDeathNative.IsDungeonLocation(loc)
EndFunction

Event OnSleepStart(Float afSleepStartTime, Float afDesiredSleepEndTime)
    sleepStarts += 1
    sleepBed = ESDeathNative.LastActivatedBed(afSleepStartTime)
    sleepWasOwned = false
    If sleepBed
        sleepWasOwned = IsEligibleBed(sleepBed)
    EndIf
    Debug.Trace("[Elder Souls Death] Sleep start bed=" + sleepBed + " eligible=" + sleepWasOwned)
EndEvent

Event OnSleepStop(Bool abInterrupted)
    sleepStops += 1
    lastSleepInterrupted = abInterrupted
    Debug.Trace("[Elder Souls Death] Sleep stop interrupted=" + abInterrupted)
    If abInterrupted || RespawnPhase != 0 || !initialized
        sleepBed = None
        Return
    EndIf
    If sleepBed && IsEligibleBed(sleepBed)
        PlayerMarker.MoveTo(sleepBed)
        PO3_SKSEFunctions.MoveToNearestNavmeshLocation(PlayerMarker)
        checkpointSource = sleepBed
        checkpointKind = 1
        checkpointDomain = RealmPolicy.DomainKey(RealmPolicy.DomainAt(sleepBed))
        Debug.Notification("Your respawn point has been updated")
    EndIf
    sleepBed = None
    trainingPending = true
    If SaveTheGame(1, 1.0) < 0
        Return
    EndIf
    trainingPending = false
    ShowTrainingPanel()
EndEvent

Function ReturnScroll()
    If restricted && PlayerRef.GetItemCount(ElderSouls_Death_ElderScroll) == 0
        PlayerRef.AddItem(ElderSouls_Death_ElderScrollAlias.GetReference())
    EndIf
EndFunction

ElderSouls_Death_ElderScrollSaveScript Function ScrollScript()
    Return ElderSouls_Death_ElderScrollAlias.GetReference() as ElderSouls_Death_ElderScrollSaveScript
EndFunction

; [Saving] bRestrictSaving, read once at game start, decides who saves. Restricted saving holds the engine's save block
; and keeps one Elder Scroll; normal saving leaves saving to the player and takes the scroll away. A game that switches
; to restricted saving gets its scroll back at once.
Function ApplySaveRule()
    Bool wasRestricted = restricted
    restricted = ESDeathNative.IsSaveRestricted()
    HoldSavingBlock()
    If !restricted
        ScrollScript().Withdraw()
    ElseIf !wasRestricted
        ReturnScroll()
    EndIf
EndFunction

; Writes only the engine's save bit. A respawn holds it in both modes. Normal saving never lifts another script's block,
; which always sets the wait bit as well.
Function HoldSavingBlock()
    If restricted || RespawnPhase != 0
        ESDeathNative.SetSavingBlocked(true)
    ElseIf !ESDeathNative.IsWaitingBlocked()
        ESDeathNative.SetSavingBlocked(false)
    EndIf
EndFunction

Bool Function MenuOpen()
    Return Utility.IsInMenuMode() || UI.IsMenuOpen("BookMenu") || UI.IsMenuOpen("InventoryMenu") || UI.IsMenuOpen("Sleep/Wait Menu") || UI.IsMenuOpen("Journal Menu") || UI.IsMenuOpen("CustomMenu")
EndFunction

Bool Function Replaced(Int loaded)
    Return loaded != ESDeathNative.LoadGeneration()
EndFunction

; Saves where the player stands while saving is restricted. Kind 1 is a start, checkpoint or sleep save and also returns
; a missing scroll; kind 2 is an Elder Scroll save. Saves run one at a time. The request waits until no menu is open,
; then settle seconds, and is skipped while another script blocks saving. The engine runs a requested save on a later
; frame and refuses it if the block is back by then, so the block stays open until the co-save counter shows a written
; save, or for 5 seconds. Returns 1 when a save was written and 0 when none was. Returns -1 when a load replaced this
; game first; RecoverAfterLoad then finishes the caller's work from the saved state.
Int Function SaveTheGame(Int kind, Float settle = 0.0)
    If !restricted || RespawnPhase != 0
        Return 0
    EndIf
    Int loaded = ESDeathNative.LoadGeneration()
    While pendingSave != 0
        Utility.Wait(0.2)
        If Replaced(loaded)
            Return -1
        EndIf
    EndWhile
    pendingSave = kind
    If kind == 1
        ReturnScroll()
    EndIf
    While MenuOpen()
        Utility.Wait(0.1)
        If Replaced(loaded)
            Return -1
        EndIf
    EndWhile
    If settle > 0.0
        Utility.Wait(settle)
        If Replaced(loaded)
            Return -1
        EndIf
    EndIf
    Int written = 0
    If RespawnPhase == 0 && !ESDeathNative.IsWaitingBlocked()
        Int before = ESDeathNative.SaveCount()
        saveRequested = true
        ESDeathNative.SetSavingBlocked(false)
        Game.RequestSave()
        Float deadline = Utility.GetCurrentRealTime() + 5.0
        While ESDeathNative.SaveCount() == before && Utility.GetCurrentRealTime() < deadline
            Utility.Wait(0.1)
            If Replaced(loaded)
                Return -1
            EndIf
        EndWhile
        If Replaced(loaded)
            Return -1
        EndIf
        If ESDeathNative.SaveCount() != before
            written = 1
        EndIf
        saveRequested = false
        HoldSavingBlock()
    EndIf
    pendingSave = 0
    Debug.Trace("[Elder Souls Death] Save kind=" + kind + " written=" + written)
    Return written
EndFunction

Bool Function IsUnsafePlace(ObjectReference place)
    Int domain = RealmPolicy.GuardDomainAt(place)
    If domain >= 0
        If checkpointKind != 2 || RealmPolicy.DomainSlot(checkpointDomain) != domain || !checkpointSource || !ESDeathNative.IsReferenceAvailable(checkpointSource)
            Return true
        EndIf
    EndIf
    Bool released = RealmPolicy.ReleasedDomain(RealmPolicy.DomainAt(place))
    Location loc = place.GetCurrentLocation()
    If !released && (ESDeathNative.IsUnsafeCell(place.GetParentCell()) || (loc && loc.HasKeyword(LocTypeJail)))
        Return true
    EndIf
    Return RealmPolicy.WorldFlagBlocked(place.GetWorldSpace())
EndFunction

Bool Function IsEligibleBed(ObjectReference bed)
    Return !FastTravelVetoed() && IsSafeOwnedBed(bed)
EndFunction

Bool Function IsSafeOwnedBed(ObjectReference bed)
    Int domain = RealmPolicy.DomainAt(bed)
    If RealmPolicy.GuardDomainAt(bed) >= 0 || RealmPolicy.QuestRecoveryDomain(domain)
        Return false
    EndIf
    Return ESDeathNative.CanUseOwnedBed(bed) && !IsDungeonBed(bed) && !IsUnsafePlace(bed)
EndFunction

Bool Function RestorableCheckpoint(ObjectReference source, Int kind, Int domain)
    If !source || !ESDeathNative.IsReferenceAvailable(source) || RealmPolicy.DomainAt(source) != domain
        Return false
    EndIf
    If kind == 1
        Return IsSafeOwnedBed(source)
    ElseIf kind == 2
        Return RealmPolicy.CheckpointDomain(source) == domain && RealmPolicy.CheckpointVerified(domain)
    EndIf
    Return kind == 0 && !IsUnsafePlace(source)
EndFunction

; A checkpoint that stopped being restorable, such as an expired inn rental, falls back to the first respawn point in the open world.
Function LoseCheckpoint(Bool openWorld)
    ObjectReference lost = checkpointSource
    ObjectReference fallback = InitialCheckpointRef
    Int fallbackDomain = RealmPolicy.DomainAt(fallback)
    If openWorld && !firstCheckpointPending && RestorableCheckpoint(fallback, 0, fallbackDomain)
        checkpointSource = fallback
        checkpointKind = 0
        checkpointDomain = RealmPolicy.DomainKey(fallbackDomain)
        PlayerMarker.MoveTo(fallback)
        PO3_SKSEFunctions.MoveToNearestNavmeshLocation(PlayerMarker)
        If lost && lost != fallback
            String place = "where your journey began"
            Location loc = fallback.GetCurrentLocation()
            If loc && loc.GetName()
                place = loc.GetName()
            EndIf
            Debug.Notification("Your resting place is lost; you will wake at " + place)
        EndIf
        Return
    EndIf
    checkpointSource = None
    checkpointKind = -1
    checkpointDomain = ""
    If lost
        Debug.Notification("Your resting place is lost")
    EndIf
EndFunction

Function EnsureDomainStack()
    If domainStack
        Return
    EndIf
    ; An Int[] save restores into these String[] variables as None. Depth is an Int and survives, so the
    ; next walk would index None and leave that stale depth in place. Start the stack over.
    domainStack = new String[128]
    sourceStack = new ObjectReference[128]
    kindStack = new Int[128]
    sourceDomainStack = new String[128]
    domainDepth = 0
EndFunction

Function ObserveDomain()
    If !initialized || RespawnPhase != 0 || observingDomain
        Return
    EndIf
    EnsureDomainStack()
    observingDomain = true
    Int current = RealmPolicy.DomainAt(PlayerRef)
    String residentKey = RealmPolicy.DomainKey(current)
    Int resident = domainDepth - 1
    While resident >= 0 && domainStack[resident] != residentKey
        resident -= 1
    EndWhile
    If resident < 0 && !RealmPolicy.DomainBlocked(current) && !RealmPolicy.QuestRecoveryDomain(current)
        current = RealmPolicy.GuardDomainAt(PlayerRef)
        residentKey = RealmPolicy.DomainKey(current)
    EndIf
    Bool leaving = false
    Int ancestor = domainDepth - 1
    While ancestor >= 0 && domainStack[ancestor] != residentKey
        ancestor -= 1
    EndWhile
    If current < 0 || ancestor >= 0
        While domainDepth > ancestor + 1
            leaving = true
            domainDepth -= 1
            checkpointSource = sourceStack[domainDepth]
            checkpointKind = kindStack[domainDepth]
            checkpointDomain = sourceDomainStack[domainDepth]
            sourceStack[domainDepth] = None
            domainStack[domainDepth] = ""
        EndWhile
        If !leaving
            observingDomain = false
            RestoreLitCheckpoint(current)
            WarnLocation(PlayerRef.GetCurrentLocation())
            Return
        EndIf
        If checkpointSource && RestorableCheckpoint(checkpointSource, checkpointKind, RealmPolicy.DomainSlot(checkpointDomain))
            PlayerMarker.MoveTo(checkpointSource)
            PO3_SKSEFunctions.MoveToNearestNavmeshLocation(PlayerMarker)
        Else
            LoseCheckpoint(ancestor < 0)
        EndIf
    ElseIf domainDepth < RealmPolicy.DomainCount()
        domainStack[domainDepth] = residentKey
        sourceStack[domainDepth] = checkpointSource
        kindStack[domainDepth] = checkpointKind
        sourceDomainStack[domainDepth] = checkpointDomain
        domainDepth += 1
        checkpointSource = None
        checkpointKind = -1
        checkpointDomain = ""
    EndIf
    RestoreLitCheckpoint(current)
    observingDomain = false
    WarnLocation(PlayerRef.GetCurrentLocation())
EndFunction

Function EarnCheckpoint(ObjectReference source, ObjectReference activatorRef)
    If activatorRef != PlayerRef
        Return
    EndIf
    ObserveDomain()
    If !SelectCheckpoint(source)
        Return
    EndIf
    RealmPolicy.CheckpointFlame(source).EnableNoWait()
    Debug.Notification("Bonfire lit")
    SaveTheGame(1)
EndFunction

Bool Function SelectCheckpoint(ObjectReference source)
    If !initialized || RespawnPhase != 0 || FastTravelVetoed() || !source || !ESDeathNative.IsReferenceAvailable(source)
        Return false
    EndIf
    Int domain = RealmPolicy.CheckpointDomain(source)
    If domain < 0 || domain != RealmPolicy.DomainAt(PlayerRef) || !RealmPolicy.CheckpointVerified(domain) || RealmPolicy.QuestRecoveryDomain(domain)
        Return false
    EndIf
    checkpointSource = source
    checkpointKind = 2
    checkpointDomain = RealmPolicy.DomainKey(domain)
    If IsUnsafePlace(PlayerRef)
        checkpointSource = None
        checkpointKind = -1
        checkpointDomain = ""
        Return false
    EndIf
    PlayerMarker.MoveTo(source)
    PO3_SKSEFunctions.MoveToNearestNavmeshLocation(PlayerMarker)
    Return true
EndFunction

Function RestoreLitCheckpoint(Int domain)
    If checkpointSource || domain < 0
        Return
    EndIf
    ObjectReference source = RealmPolicy.CheckpointReference(domain)
    ObjectReference flame = RealmPolicy.CheckpointFlame(source)
    If source && flame && !flame.IsDisabled()
        SelectCheckpoint(source)
    EndIf
EndFunction

; The vanilla werewolf and vampire lord change quests disable fast travel for the whole transformation.
Bool Function FastTravelVetoed()
    Return !Game.IsFastTravelControlsEnabled() && !ESDeathNative.IsPlayerTransformationActive()
EndFunction

; An accepted entry counts as warned until the player arrives, for one replay in the cell where it was accepted.
Bool Function WarnedOrAccepted(Form token)
    Int version = generation
    If WarnedLocations.HasForm(token)
        Return true
    EndIf
    If !token || !acceptedTokens
        Return false
    EndIf
    Int entry = acceptedTokens.Find(token)
    If entry < 0
        Return false
    EndIf
    Cell acceptedCell = acceptedCells[entry]
    Float acceptedAt = acceptedTimes[entry]
    Bool replay = PlayerRef.GetParentCell() == acceptedCell && Utility.GetCurrentRealTime() - acceptedAt < 10.0
    Return (version == generation && replay) || WarnedLocations.HasForm(token)
EndFunction

Function AcceptEntry(Form token)
    If !token
        Return
    EndIf
    Int version = generation
    Cell sourceCell = PlayerRef.GetParentCell()
    Float now = Utility.GetCurrentRealTime()
    If version != generation
        Return
    EndIf
    If !acceptedTokens
        acceptedCells = new Cell[128]
        acceptedTimes = new Float[128]
        acceptedTokens = new Form[128]
    EndIf
    Int entry = acceptedTokens.Find(token)
    If entry < 0
        entry = acceptedTokens.Find(None)
    EndIf
    acceptedCells[entry] = sourceCell
    acceptedTimes[entry] = now
    acceptedTokens[entry] = token
EndFunction

Function WarnLocation(Location loc)
    If !initialized || RespawnPhase != 0 || warningLocation
        Return
    EndIf
    warningLocation = true
    Int version = generation
    Int domain = RealmPolicy.EntryWarningDomain(PlayerRef)
    Form token = RealmPolicy.DomainToken(domain)
    If !token
        token = loc
    EndIf
    If !token
        token = PlayerRef.GetParentCell()
    EndIf
    If version != generation
        Return
    EndIf
    Bool refresh = false
    If acceptedTokens
        Int[] domains = ESDeathNative.DomainsAt(PlayerRef)
        Int i = 0
        While i < domains.Length
            Form accepted = RealmPolicy.DomainToken(domains[i])
            If version != generation
                Return
            EndIf
            Int entry = acceptedTokens.Find(accepted)
            If accepted && entry >= 0
                Bool alreadyWarned = WarnedLocations.HasForm(accepted)
                If version != generation
                    Return
                EndIf
                If !alreadyWarned
                    WarnedLocations.AddForm(accepted)
                    refresh = true
                EndIf
                If version != generation
                    Return
                EndIf
                acceptedCells[entry] = None
                acceptedTimes[entry] = 0.0
                acceptedTokens[entry] = None
                If domain < 0 && i == 0
                    token = accepted
                EndIf
            EndIf
            i += 1
        EndWhile
    EndIf
    If !WarnedLocations.HasForm(token) && (IsUnsafePlace(PlayerRef) || RealmPolicy.QuestRecoveryDomain(domain) || FastTravelVetoed())
        WarnedLocations.AddForm(token)
        ESDeathNative.RefreshEntryWarnings()
        NoRespawnWarning.Show()
    ElseIf refresh
        ESDeathNative.RefreshEntryWarnings()
    EndIf
    If version == generation
        warningLocation = false
    EndIf
EndFunction

Int Function EntryWarningDomain(ObjectReference destination)
    Int domain = RealmPolicy.EntryWarningDomain(destination)
    If domain == RealmPolicy.EntryWarningDomain(PlayerRef) || (domain >= 0 && WarnedOrAccepted(RealmPolicy.DomainToken(domain)))
        Return -1
    EndIf
    Return domain
EndFunction

Int Function ScriptedEntryWarningDomain(ObjectReference destination)
    Int domain = RealmPolicy.DomainAt(destination)
    If domain < 0 || WarnedOrAccepted(RealmPolicy.DomainToken(domain))
        Return -1
    EndIf
    If domain == RealmPolicy.DomainAt(PlayerRef) && RealmPolicy.DomainBlocked(domain)
        Return -1
    EndIf
    Return domain
EndFunction

Bool Function ConfirmScriptedEntry(ObjectReference destination)
    Int domain = ScriptedEntryWarningDomain(destination)
    If domain < 0
        Return true
    EndIf
    If entryPromptOpen
        Return false
    EndIf
    entryPromptOpen = true
    Int version = generation
    Int choice = EntryWarning.Show()
    entryPromptOpen = false
    If version != generation || RespawnPhase != 0 || choice != 0
        Return false
    EndIf
    AcceptEntry(RealmPolicy.DomainToken(domain))
    Return true
EndFunction

; Warns before a forced transition that the player cannot decline, such as a scene line that moves the quest on.
Function NotifyScriptedEntry(ObjectReference destination)
    Int domain = ScriptedEntryWarningDomain(destination)
    If domain < 0 || entryPromptOpen
        Return
    EndIf
    entryPromptOpen = true
    AcceptEntry(RealmPolicy.DomainToken(domain))
    NoRespawnWarning.Show()
    entryPromptOpen = false
EndFunction

Function RequestEntryConfirmation(ObjectReference akEntry, Int domain, Int request)
    Int loaded = ESDeathNative.LoadGeneration()
    Int version = generation
    Form token = RealmPolicy.DomainToken(domain)
    If !akEntry || !token || RespawnPhase != 0
        ESDeathNative.CompleteEntryConfirmation(request, false)
        Return
    EndIf
    If WarnedOrAccepted(token)
        If ESDeathNative.CompleteEntryConfirmation(request, true)
            ESDeathNative.ContinueEntryConfirmation(request)
        EndIf
        Return
    EndIf
    If entryPromptOpen || !ESDeathNative.IsEntryRequestPending(request)
        ESDeathNative.CompleteEntryConfirmation(request, false)
        Return
    EndIf
    entryPromptOpen = true
    If !ESDeathNative.ClaimEntryPrompt(request)
        If !Replaced(loaded)
            entryPromptOpen = false
        EndIf
        Return
    EndIf
    If Replaced(loaded) || version != generation || RespawnPhase != 0
        ESDeathNative.CompleteEntryConfirmation(request, false)
        If !Replaced(loaded)
            entryPromptOpen = false
        EndIf
        Return
    EndIf
    Int choice = EntryWarning.Show()
    entryPromptOpen = false
    Bool enter = choice == 0 && version == generation && RespawnPhase == 0
    If ESDeathNative.CompleteEntryConfirmation(request, enter) && enter
        AcceptEntry(token)
        ESDeathNative.ContinueEntryConfirmation(request)
    EndIf
EndFunction

Function BeginDeath()
    If !initialized || RespawnPhase != 0 || deathPending || !ESDeathNative.IsDeathPending()
        Return
    EndIf
    deathPending = true
    ESDeathNative.BeginDeathProtection()
    Int loaded = ESDeathNative.LoadGeneration()
    Int decision = DeathDecision()
    If decision != 2
        deathPending = false
        If decision == 1
            Debug.Trace("[Elder Souls Death] Guarded defeat: vanilla death, grave unchanged")
            ESDeathNative.DeliverVanillaDeath(loaded)
        Else
            Heal()
            ESDeathNative.EndDeathProtection()
        EndIf
        Return
    EndIf
    RespawnPhase = 1
    ESDeathNative.SetSavingBlocked(true)
    deathPending = false
    generation += 1
    Int token = generation
    deathX = PlayerRef.GetPositionX()
    deathY = PlayerRef.GetPositionY()
    deathZ = PlayerRef.GetPositionZ()
    Int lostGold = PlayerRef.GetItemCount(Gold001)
    If !ESDeathNative.IsGraveGoldEnabled()
        lostGold = 0
    EndIf
    capturedGold = lostGold
    ESDeathNative.BeginDeathProtection()
    CaptureRef.MoveTo(PlayerRef, abMatchRotation = false)
    CaptureRef.SetPosition(deathX, deathY, deathZ)
    If token != generation
        Return
    EndIf
    trainingSession += 1
    If trainingOpen && UI.IsMenuOpen("CustomMenu")
        UI.CloseCustomMenu()
    EndIf
    trainingOpen = false
    ElderSouls_Death_ElderScrollSaveScript scrollReader = ScrollScript()
    If scrollReader
        scrollReader.CancelRead()
    EndIf
    LockControls()
    PlayerRef.StopCombatAlarm()
    CalmSpell.Cast(PlayerRef, PlayerRef)
    RespawnPhase = 2
    Debug.Trace("[Elder Souls Death] Accepted gold=" + lostGold + " x=" + deathX + " y=" + deathY + " z=" + deathZ)
    RunRespawn(token)
EndFunction

; 0: release in place for another recovery owner. 1: vanilla death. 2: respawn at the checkpoint.
Int Function DeathDecision()
    If RealmPolicy.OwnsRecovery(PlayerRef)
        Debug.Trace("[Elder Souls Death] Quest-owned recovery, grave unchanged")
        Return 0
    EndIf
    If RealmPolicy.QuestRecoveryDomain(RealmPolicy.DomainAt(PlayerRef))
        Debug.Trace("[Elder Souls Death] Recovery owner not ready; restoring health in place", 1)
        Return 0
    EndIf
    If PlayerRef.IsDead() || !ESDeathNative.IsDeathPending()
        Return 0
    EndIf
    ObserveDomain()
    If !checkpointSource || IsUnsafePlace(PlayerRef) || IsUnsafePlace(PlayerMarker) || FastTravelVetoed()
        Return 1
    EndIf
    Return 2
EndFunction

Function RunRespawn(Int token)
    Float protectionWait = 5.0
    If PO3_SKSEFunctions.IsActorInWater(PlayerRef)
        protectionWait = 2.0
    EndIf
    respawnDeadline = ESDeathNative.RecoverySeconds() + protectionWait
    If AwaitReady(7, protectionWait, token) == 0
        Return
    EndIf
    If !transitionOwned
        LockControls()
    EndIf
    If RespawnPhase == 1
        CaptureRef.MoveTo(PlayerRef, abMatchRotation = false)
        CaptureRef.SetPosition(deathX, deathY, deathZ)
        RespawnPhase = 2
    EndIf
    If RespawnPhase >= 3
        If !WaitDeathLayer("black", 1.0, 0.0, token)
            Return
        EndIf
    EndIf
    If RespawnPhase == 2
        If !WaitDeathLayer("youDied", 1.0, 0.15, token)
            Return
        EndIf
        If !WaitOwned(1.0, token)
            Return
        EndIf
        If !WaitDeathLayer("youDied", 0.0, 0.2, token)
            Return
        EndIf
        If !WaitDeathLayer("black", 1.0, 0.2, token)
            Return
        EndIf
        RespawnPhase = 3
    EndIf
    If RespawnPhase == 3
        GraveActive = false
        SetObjectiveDisplayed(10, false)
        GraveAlias.Clear()
        GraveLightRef.Disable()
        DeathMarker.Disable()
        DeathMarker.MoveTo(CaptureRef, abMatchRotation = false)
        PO3_SKSEFunctions.MoveToNearestNavmeshLocation(DeathMarker)
        If !WaitOwned(0.1, token)
            Return
        EndIf
        If PO3_SKSEFunctions.IsRefInWater(DeathMarker) || Math.Abs(DeathMarker.GetPositionZ() - deathZ) > 1024.0
            If safeGroundKnown && SafeGroundRef.GetWorldSpace() == DeathMarker.GetWorldSpace() && (!DeathMarker.IsInInterior() || SafeGroundRef.GetParentCell() == DeathMarker.GetParentCell())
                DeathMarker.MoveTo(SafeGroundRef)
                Debug.Notification("Your lost gold is at your last safe ground")
                Debug.Trace("[Elder Souls Death] Grave uses last safe ground")
            Else
                Debug.Trace("[Elder Souls Death] No dry same-area grave fallback", 2)
            EndIf
        EndIf
        DeathMarker.SetAngle(0.0, 0.0, 0.0)
        GraveLightRef.MoveTo(DeathMarker, GraveLightX, GraveLightY, GraveLightZ, false)
        GraveActive = true
        ReconcileGrave()
        SetActive(true)
        Int lostGold = capturedGold
        ElderSouls_Death_PlayerGold.SetValueInt(lostGold)
        If lostGold > 0
            Int carried = PlayerRef.GetItemCount(Gold001)
            PlayerRef.RemoveItem(Gold001, lostGold, true)
            ElderSouls_Death_PlayerGold.SetValueInt(carried - PlayerRef.GetItemCount(Gold001))
        EndIf
        RespawnPhase = 4
    EndIf
    If RespawnPhase >= 4
        respawnDeadline = ESDeathNative.RecoverySeconds() + 45.0
    EndIf
    Int result = 1
    If RespawnPhase == 4
        If PlayerRef.IsOnMount()
            PlayerRef.Dismount()
        EndIf
        result = AwaitReady(0, 3.0, token)
        If result > 0
            result = AwaitReady(1, 3.0, token)
        EndIf
        If result > 0
            result = AwaitReady(2, 6.0, token)
        EndIf
        If result > 0
            Heal()
            result = AwaitReady(3, 3.0, token)
        EndIf
        If result > 0
            result = AwaitReady(4, 2.0, token)
        EndIf
        If result < 0
            ForceArrival(token)
        EndIf
        If result <= 0
            Return
        EndIf
        Game.DisablePlayerControls(controls[0], controls[1], controls[2], controls[3], controls[4], controls[5], controls[6], controls[7])
        PlayerRef.MoveTo(TeleportMarker)
        result = AwaitStanding(token, TeleportMarker)
        If result < 0
            ForceArrival(token)
        EndIf
        If result <= 0
            Return
        EndIf
        RespawnPhase = 5
    EndIf
    If RespawnPhase == 5
        result = AwaitReady(4, 2.0, token)
        If result < 0
            ForceArrival(token)
        EndIf
        If result <= 0
            Return
        EndIf
        PlayerRef.MoveTo(PlayerMarker)
        result = AwaitStanding(token, PlayerMarker)
        If result > 0
            result = AwaitReady(6, 3.0, token)
        EndIf
        If result < 0
            ForceArrival(token)
            Return
        EndIf
        If result == 0
            Return
        EndIf
        FinishRespawn(token)
    EndIf
EndFunction

; Readiness checks: 0 dismounted, 1 revert requested, 2 transformation reverted, 3 ragdoll settled,
; 4 prepared for the move, 5 standing, 6 arrived, 7 death protection engaged.
Bool Function Ready(Int check)
    If check == 0
        Return !PlayerRef.IsOnMount()
    ElseIf check == 1
        Return ESDeathNative.RevertPlayerTransformation()
    ElseIf check == 2
        Return ESDeathNative.IsPlayerTransformationReverted()
    ElseIf check == 3
        Return ESDeathNative.IsPlayerRagdollSettled()
    ElseIf check == 4
        Return ESDeathNative.PreparePlayerForMove(false)
    ElseIf check == 5
        Return ESDeathNative.FinishPlayerArrival()
    ElseIf check == 6
        Return ESDeathNative.FinishPlayerArrival()
    EndIf
    Return ESDeathNative.BeginDeathProtection()
EndFunction

String Function CheckName(Int check)
    If check == 0
        Return "dismount"
    ElseIf check == 1
        Return "transformation revert request"
    ElseIf check == 2
        Return "transformation revert"
    ElseIf check == 3
        Return "ragdoll settle"
    ElseIf check == 4
        Return "move preparation"
    ElseIf check == 5
        Return "standing"
    ElseIf check == 6
        Return "arrival"
    EndIf
    Return "death protection"
EndFunction

; Returns 1 when ready, 0 when a newer generation owns the respawn, -1 when the step or respawn deadline passed.
Int Function AwaitReady(Int check, Float seconds, Int token)
    Float deadline = ESDeathNative.RecoverySeconds() + seconds
    If deadline > respawnDeadline
        deadline = respawnDeadline
    EndIf
    While token == generation && !Ready(check)
        If ESDeathNative.RecoverySeconds() >= deadline
            Debug.Trace("[Elder Souls Death] Respawn wait timed out: " + CheckName(check), 1)
            Return -1
        EndIf
        If check == 5
            PlayerRef.RestoreActorValue("Health", 1000000.0)
        EndIf
        Utility.Wait(0.1)
    EndWhile
    If token != generation
        Return 0
    EndIf
    Return 1
EndFunction

Int Function AwaitStanding(Int token, ObjectReference destination)
    Float deadline = ESDeathNative.RecoverySeconds() + 20.0
    While token == generation && (!PlayerRef.Is3DLoaded() || PlayerRef.GetWorldSpace() != destination.GetWorldSpace() || (destination.IsInInterior() && PlayerRef.GetParentCell() != destination.GetParentCell()) || PlayerRef.GetDistance(destination) > 128.0)
        If ESDeathNative.RecoverySeconds() >= deadline || ESDeathNative.RecoverySeconds() >= respawnDeadline
            Debug.Trace("[Elder Souls Death] Respawn wait timed out: destination arrival", 1)
            Return -1
        EndIf
        Utility.Wait(0.1)
    EndWhile
    If token != generation
        Return 0
    EndIf
    Return AwaitReady(5, 20.0, token)
EndFunction

; 1.5.3 dispelled every spell on the player at death, so a poison or fire effect cannot hurt the respawned player.
Function Heal()
    PlayerRef.DispelAllSpells()
    PlayerRef.RestoreActorValue("Health", 1000000.0)
    PlayerRef.RestoreActorValue("Stamina", 1000000.0)
    CureSpell.Cast(PlayerRef, PlayerRef)
EndFunction

Function ForceArrival(Int token)
    Debug.Trace("[Elder Souls Death] Respawn deadline reached; forcing arrival at the checkpoint", 1)
    Heal()
    PlayerRef.MoveTo(PlayerMarker)
    While token == generation
        If !ESDeathNative.RequestZeroForceGetUp()
            Utility.Wait(0.1)
        Else
            respawnDeadline = ESDeathNative.RecoverySeconds() + 20.0
            If AwaitStanding(token, PlayerMarker) > 0 && ESDeathNative.FinishPlayerArrival()
                FinishRespawn(token)
                Return
            EndIf
        EndIf
        Debug.Trace("[Elder Souls Death] Forced arrival standing gate failed; retrying zero-force get-up", 1)
    EndWhile
EndFunction

Bool Function WaitOwned(Float duration, Int token)
    Utility.Wait(duration)
    Return token == generation
EndFunction

Bool Function WaitDeathLayer(String layer, Float alpha, Float seconds, Int token)
    If token != generation
        Return false
    EndIf
    Int request = ESDeathNative.SetDeathLayer(layer, alpha, seconds)
    Float deadline = ESDeathNative.RecoverySeconds() + seconds + 5.0
    While token == generation && !ESDeathNative.IsDeathLayerDisplayed(request)
        If ESDeathNative.RecoverySeconds() >= deadline
            If token != generation
                Return false
            EndIf
            Debug.Trace("[Elder Souls Death] Presentation did not display " + layer, 2)
            AbortRespawn(token)
            Return false
        EndIf
        Utility.Wait(0.05)
    EndWhile
    Return token == generation
EndFunction

Function RememberIdleControls()
    If RespawnPhase != 0 || deathPending || !initialized
        Return
    EndIf
    If UI.IsMenuOpen("Loading Menu") || UI.IsMenuOpen("Main Menu")
        Return
    EndIf
    If PlayerRef.GetActorValue("Health") <= 0 || PO3_SKSEFunctions.GetActorKnockState(PlayerRef) != 0
        Return
    EndIf
    restoreMovement = Game.IsMovementControlsEnabled()
    restoreFighting = Game.IsFightingControlsEnabled()
    restoreCamSwitch = Game.IsCamSwitchControlsEnabled()
    restoreLooking = Game.IsLookingControlsEnabled()
    restoreSneaking = Game.IsSneakingControlsEnabled()
    restoreMenu = Game.IsMenuControlsEnabled()
    restoreActivate = Game.IsActivateControlsEnabled()
    restoreJournal = Game.IsJournalControlsEnabled()
    idleControlsKnown = true
    Debug.Trace("[Elder Souls Death] Idle controls movement=" + restoreMovement + " fighting=" + restoreFighting + " looking=" + restoreLooking)
EndFunction

Function LockControls()
    controls[0] = Game.IsMovementControlsEnabled()
    controls[1] = Game.IsFightingControlsEnabled()
    controls[2] = Game.IsCamSwitchControlsEnabled()
    controls[3] = Game.IsLookingControlsEnabled()
    controls[4] = Game.IsSneakingControlsEnabled()
    controls[5] = Game.IsMenuControlsEnabled()
    controls[6] = Game.IsActivateControlsEnabled()
    controls[7] = Game.IsJournalControlsEnabled()
    Game.DisablePlayerControls(controls[0], controls[1], controls[2], controls[3], controls[4], controls[5], controls[6], controls[7])
    transitionOwned = true
EndFunction

Function FinishRespawn(Int token)
    While token == generation
        If !ESDeathNative.FinishPlayerArrival()
            Utility.Wait(0.1)
        ElseIf WaitDeathLayer("black", 0.0, 0.2, token) && CompleteRespawn(token)
            Return
        ElseIf token == generation
            ESDeathNative.SetDeathLayer("black", 1.0, 0.0)
        EndIf
    EndWhile
EndFunction

Bool Function CompleteRespawn(Int token)
    Bool movement = restoreMovement || controls[0]
    Bool fighting = restoreFighting || controls[1]
    Bool camSwitch = restoreCamSwitch || controls[2]
    Bool looking = restoreLooking || controls[3]
    Bool sneaking = restoreSneaking || controls[4]
    Bool menu = restoreMenu || controls[5]
    Bool activate = restoreActivate || controls[6]
    Bool journal = restoreJournal || controls[7]
    If token != generation
        Return false
    EndIf
    If !ESDeathNative.FinishPlayerArrival()
        Debug.Trace("[Elder Souls Death] Reveal refused: player is not standing", 1)
        Return false
    EndIf
    ESDeathNative.EndDeathProtection()
    If transitionOwned && idleControlsKnown
        Debug.Trace("[Elder Souls Death] Restore idle controls movement=" + movement + " fighting=" + fighting + " looking=" + looking)
        Game.EnablePlayerControls(movement, fighting, camSwitch, looking, sneaking, menu, activate, journal)
    ElseIf transitionOwned
        Debug.Trace("[Elder Souls Death] Restore lock controls movement=" + controls[0])
        Game.EnablePlayerControls(controls[0], controls[1], controls[2], controls[3], controls[4], controls[5], controls[6], controls[7])
    EndIf
    transitionOwned = false
    RespawnPhase = 0
    HoldSavingBlock()
    RegisterForSingleUpdate(2.0)
    Debug.Trace("[Elder Souls Death] Respawn complete")
    Return true
EndFunction

Function AbortRespawn(Int token)
    If token != generation
        Return
    EndIf
    generation += 1
    recoveryAbort = 1
    ESDeathNative.SetDeathLayer("black", 1.0, 0.0)
    PlayerRef.RestoreActorValue("Health", 1000000.0)
    RegisterForSingleUpdate(0.1)
    Debug.Trace("[Elder Souls Death] Presentation failed; recovering alive at the checkpoint before releasing controls", 2)
EndFunction

Function ContinueAbort()
    Int token = generation
    PlayerRef.RestoreActorValue("Health", 1000000.0)
    If recoveryAbort == 1
        If !ESDeathNative.RevertPlayerTransformation() || !ESDeathNative.IsPlayerTransformationReverted()
            RegisterForSingleUpdate(0.1)
            Return
        EndIf
        Heal()
        ESDeathNative.PreparePlayerForMove(true)
        PlayerRef.MoveTo(PlayerMarker)
        recoveryAbort = 2
        RegisterForSingleUpdate(0.1)
        Return
    EndIf
    PlayerRef.RestoreActorValue("Health", 1000000.0)
    If Ready(5) && Ready(6) && CompleteRespawn(token)
        recoveryAbort = 0
        ESDeathNative.ClearDeathPresentation()
    Else
        RegisterForSingleUpdate(0.1)
    EndIf
EndFunction

Function RecoverAfterLoad()
    If !initialized
        RegisterForSingleUpdate(5.0)
        Return
    EndIf
    generation += 1
    trainingSession += 1
    trainingOpen = false
    sleepBed = None
    ElderSouls_Death_ElderScrollSaveScript scrollReader = ScrollScript()
    If scrollReader
        scrollReader.CancelRead()
    EndIf
    observingDomain = false
    EnsureDomainStack()
    deathPending = false
    entryPromptOpen = false
    warningLocation = false
    acceptedTokens = None
    acceptedCells = None
    acceptedTimes = None
    RegisterForSleep()
    RegisterForMenu("CustomMenu")
    RegisterForSingleUpdate(2.0)
    MigrateDeathOwner()
    ESDeathNative.SetDeathArmed(true)
    ; A save written inside SaveTheGame's open window finishes its caller's work here; that stack abandons on load.
    Bool scrollSaved = pendingSave == 2 && saveRequested
    pendingSave = 0
    saveRequested = false
    ApplySaveRule()
    If scrollSaved
        ScrollScript().FinishSave(true)
    EndIf
    reopenTraining = trainingPending
    trainingPending = false
    If ESDeathNative.WasDeathStateDiscarded() && (RespawnPhase != 0 || recoveryAbort != 0 || transitionOwned)
        RespawnPhase = 0
        recoveryAbort = 0
        transitionOwned = false
        ESDeathNative.EndDeathProtection()
        DeathScreen.Stop(PlayerRef)
        BlackHold.Remove()
        FadeOut.Remove()
        FadeIn.Remove()
        ESDeathNative.ClearDeathPresentation()
        Game.EnablePlayerControls()
        HoldSavingBlock()
        ReconcileGrave()
        Debug.Trace("[Elder Souls Death] Discarded unsupported saved respawn without resuming its phase")
        Return
    EndIf
    If recoveryAbort != 0
        ESDeathNative.BeginDeathProtection()
        ReconcileGrave()
        RegisterForSingleUpdate(0.1)
        Return
    EndIf
    If RespawnPhase != 0
        ESDeathNative.SetDeathLayer("black", 1.0, 0.0)
        ESDeathNative.BeginDeathProtection()
        ReconcileGrave()
        RunRespawn(generation)
    Else
        ESDeathNative.EndDeathProtection()
        ESDeathNative.SetDeathLayer("black", 0.0, 0.0)
        ESDeathNative.SetDeathLayer("youDied", 0.0, 0.0)
        ReconcileGrave()
    EndIf
EndFunction

Function MigrateDeathOwner()
    If deathOwnerVersion != 0 || RealmPolicy.OwnsRecovery(PlayerRef)
        Return
    EndIf
    PlayerRef.GetActorBase().SetEssential(false)
    DeathScreen.Stop(PlayerRef)
    BlackHold.Remove()
    FadeOut.Remove()
    FadeIn.Remove()
    If RespawnPhase != 0
        capturedGold = ElderSouls_Death_PlayerGold.GetValueInt()
        Heal()
        PlayerRef.SetNoBleedoutRecovery(noBleedoutRecoveryBeforeDeath)
    EndIf
    deathOwnerVersion = 1
    Debug.Trace("[Elder Souls Death] Migrated legacy essential ownership")
EndFunction

Function ReconcileGrave()
    If GraveActive
        GraveAlias.ForceRefTo(DeathMarker)
        DeathMarker.EnableNoWait()
        GraveLightRef.EnableNoWait()
        SetObjectiveDisplayed(10, true)
    Else
        SetObjectiveDisplayed(10, false)
        GraveAlias.Clear()
        GraveLightRef.DisableNoWait()
        If DeathMarker
            DeathMarker.DisableNoWait()
        EndIf
    EndIf
EndFunction

Function RecoverGold(ObjectReference activatorRef)
    If activatorRef != PlayerRef || !GraveActive || RespawnPhase != 0
        Return
    EndIf
    GraveActive = false
    Int amount = ElderSouls_Death_PlayerGold.GetValueInt()
    ElderSouls_Death_PlayerGold.SetValueInt(0)
    ReconcileGrave()
    If amount > 0
        PlayerRef.AddItem(Gold001, amount, false)
    EndIf
    Debug.Trace("[Elder Souls Death] Recovered gold=" + amount)
EndFunction

Int Function SkillSum()
    Int total = 0
    Int i = 0
    While i < 18
        total += PlayerRef.GetBaseActorValue(skills[i]) as Int
        total += Game.GetSkillLegendaryLevel(skills[i]) * 85
        i += 1
    EndWhile
    Return total
EndFunction

Int Function CostForSum(Int total)
    Return (Math.Pow(total, 2.0) * 0.018 - total - 300.0) as Int
EndFunction

Function ShowTrainingPanel()
    If !ESDeathNative.IsSkillTrainingEnabled() || trainingOpen || RespawnPhase != 0 || UI.IsMenuOpen("CustomMenu")
        Return
    EndIf
    trainingOpen = true
    trainingSession += 1
    RegisterForModEvent("ElderSouls_TrainingReady", "OnTrainingReady")
    RegisterForModEvent("ElderSouls_TrainingConfirm", "OnTrainingConfirm")
    RegisterForModEvent("ElderSouls_TrainingCancel", "OnTrainingCancel")
    UI.OpenCustomMenu("eldersouls_training")
EndFunction

Event OnTrainingReady(String eventName, String strArg, Float numArg, Form sender)
    If !trainingOpen || RespawnPhase != 0
        UI.CloseCustomMenu()
        Return
    EndIf
    Int[] ranks = new Int[18]
    Int i = 0
    While i < 18
        ranks[i] = PlayerRef.GetBaseActorValue(skills[i]) as Int
        i += 1
    EndWhile
    UI.InvokeInt("CustomMenu", "_root.ES_InitSession", trainingSession)
    UI.InvokeIntA("CustomMenu", "_root.ES_SetRanks", ranks)
    UI.InvokeInt("CustomMenu", "_root.ES_SetSum", SkillSum())
    UI.InvokeInt("CustomMenu", "_root.ES_SetGold", PlayerRef.GetItemCount(Gold001))
EndEvent

Event OnTrainingCancel(String eventName, String strArg, Float numArg, Form sender)
    If !trainingOpen || numArg as Int != trainingSession
        Return
    EndIf
    trainingOpen = false
    UI.CloseCustomMenu()
EndEvent

Event OnMenuClose(String menuName)
    trainingOpen = false
EndEvent

Event OnTrainingConfirm(String eventName, String strArg, Float numArg, Form sender)
    If !trainingOpen || numArg as Int != trainingSession || RespawnPhase != 0
        If UI.IsMenuOpen("CustomMenu")
            UI.CloseCustomMenu()
        EndIf
        Return
    EndIf
    trainingOpen = false
    String[] fields = StringUtil.Split(strArg, ",")
    If fields.Length != 19
        UI.CloseCustomMenu()
        Return
    EndIf
    Int totalPaid = 0
    Int ranksBought = 0
    Bool changed = false
    Int i = 0
    While i < 18 && !changed && RespawnPhase == 0
        Int target = fields[i] as Int
        Int current = PlayerRef.GetBaseActorValue(skills[i]) as Int
        If target < current || target > 100
            changed = true
        EndIf
        While current < target && !changed && RespawnPhase == 0
            Int price = CostForSum(SkillSum())
            If price <= 0 || PlayerRef.GetItemCount(Gold001) < price
                changed = true
            Else
                Game.IncrementSkill(skills[i])
                Int after = PlayerRef.GetBaseActorValue(skills[i]) as Int
                If after > current
                    PlayerRef.RemoveItem(Gold001, price, false)
                    totalPaid += price
                    ranksBought += 1
                    current = after
                Else
                    changed = true
                EndIf
            EndIf
        EndWhile
        i += 1
    EndWhile
    UI.CloseCustomMenu()
    If changed || totalPaid != fields[18] as Int
        Debug.Notification("Training changed. Applied " + ranksBought + " ranks for " + totalPaid + " gold")
    ElseIf ranksBought > 0
        Debug.Notification("Trained " + ranksBought + " ranks for " + totalPaid + " gold")
    EndIf
    Debug.Trace("[Elder Souls Death] Training ranks=" + ranksBought + " charged=" + totalPaid + " preview=" + fields[18])
EndEvent

Function SetAttributionTracing(Bool enabled)
    If enabled
        PO3_Events_Form.RegisterForActorKilled(self)
    Else
        PO3_Events_Form.UnregisterForActorKilled(self)
    EndIf
EndFunction

Event OnActorKilled(Actor victim, Actor killer)
    Debug.Trace("[Elder Souls Death] Observed KILL victim=" + victim + " killer=" + killer + " playerGold=" + PlayerRef.GetItemCount(Gold001))
EndEvent

Bool Function IsSavePending()
    Return pendingSave != 0
EndFunction

Bool Function IsInitialized()
    Return initialized
EndFunction

Int Function GetRespawnPhase()
    Return RespawnPhase
EndFunction

ObjectReference Function GetGraveReference()
    Return DeathMarker
EndFunction

ObjectReference Function GetCheckpointReference()
    Return PlayerMarker
EndFunction

ObjectReference Function GetCheckpointSource()
    Return checkpointSource
EndFunction

Int Function GetCheckpointKind()
    Return checkpointKind
EndFunction

Int Function GetCheckpointDomain()
    Return RealmPolicy.DomainSlot(checkpointDomain)
EndFunction

Int Function GetDomainDepth()
    Return domainDepth
EndFunction

Int Function GetSleepStartCount()
    Return sleepStarts
EndFunction

Int Function GetSleepStopCount()
    Return sleepStops
EndFunction

Bool Function WasLastSleepInterrupted()
    Return lastSleepInterrupted
EndFunction

Function SetRecoverySuspended(Quest akOwner, Bool suspended)
    If !initialized || !RealmPolicy.SetRecoverySuspended(akOwner, suspended)
        Return
    EndIf
    If suspended
        BeginDeath()
    EndIf
EndFunction

Bool Function IsRecoverySuspended(Quest akOwner)
    Return initialized && RealmPolicy.IsRecoverySuspended(akOwner)
EndFunction
