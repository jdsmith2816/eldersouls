# Elder Souls death native bridge

`ElderSoulsDeath.dll` intercepts the player's kill virtual before death or bleedout. The controller owns the gold ledger, grave, respawn phases, realm policy and warnings. The bridge owns kill acceptance, collapse physics, the death presentation menu, paired-idle and decapitation guards, cancellable player activation, bed activation records and guarded-entry shaders. Ordinary respawns never set essential or deferred kill and never change the camera.

The target is runtime 1.6.1170 with SKSE 2.2.6. Skyrim 1.5.x and VR are not supported. A missing hook disables its feature and shows a notice. If death interception is unavailable, deaths reload the last save.

## Papyrus API

The declaration is `scripts/Source/ESDeathNative.psc`. The entry-warning interface is shared with `ElderSouls_DeathScript`.

```papyrus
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
Function SetEntryShaderCandidate(Int candidate) Global Native
```

| Function | Contract |
|---|---|
| `BeginDeathProtection` | Engage protection once. Wait for any existing synchronized animation to finish, then request a complete paralysis ragdoll. Add only the temporary Paralysis contribution needed to reach 1. Return false until the loaded actor can collapse. Retry before starting the overlay. Repeated calls do not add another contribution. A missing `KillMove` global leaves killmove selection unchanged and does not block protection. |
| `EndDeathProtection` | Remove the bridge's remaining Paralysis contribution. Restore the previous `KillMove` global if arrival has not already restored it. Release native guards and the owned saving block only after clearing native death ownership. Restore an originally open save bit only when another script's waiting block is absent. Repeated calls do nothing. |
| `SetDeathArmed` | Arm after controller initialization or recovery. Every load starts disarmed. Essential and protected recovery owners, console immortal mode and already-dead players pass through unchanged. |
| `IsDeathPending` | Report a kill owned by Elder Souls. The hook dispatches `BeginDeath`; the controller poll also reads this result in case dispatch is lost. A kill unacknowledged for 10 seconds passes through as a vanilla death. |
| `WasDeathStateDiscarded` | Report an unsupported native death-record version in this load. Its payload is not read or migrated. The controller discards its saved respawn phase, controls ownership and presentation. Unreleased-build active-save graph recovery is not supported. |
| `DeliverVanillaDeath` | Reject a caller from another load generation. Release native protection and call the chained original kill with the stored attacker and damage. The controller uses this for guarded places without changing the grave. |
| `SetDeathLayer` | Request `youDied` or `black`, alpha 0 to 1, over the given seconds. Layer tokens are case-insensitive because Papyrus can preserve a different interned spelling. Native code sends canonical names to the movie. Return a request ID. The independent, noninteractive menu stays above loading screens across both moves. |
| `IsDeathLayerDisplayed` | Return true only after the matching movie completion callback and a native PostDisplay. Replaced requests cannot complete a newer request. |
| `ClearDeathPresentation` | Cancel the death movie only after failed-presentation recovery has confirmed standing. A queued clear cannot clear a newly owned death. |
| `IsPlayerRagdollSettled` | Reject killmoves, synchronized animations, get-up transitions, and unloaded 3D. Sample pelvis, head, hands, and foot motion. Require at least 0.5 seconds with maximum sampled bone speed at or below 3 game units per second. A player in water or swimming counts as settled 2 seconds after the first sample, because a floating body keeps drifting. If a race switch has already reset knock state to normal, preparation replaces the obsolete beast collapse with a human get-up rather than waiting for that old ragdoll to settle. |
| `CanUseOwnedBed` | Require `IsReferenceAvailable` and a furniture base. Read the reference's owner before considering its CELL. Accept the Player ActorBase or a faction in which the player currently has the required ownership rank. An absent ownership rank is -1, as in the engine. Unowned furniture and another NPC's bed fail. Friendship does not confer ownership. |
| `LastActivatedBed` | Return the bed whose activation opened the Sleep menu for the sleep that started at `sleepStartTime` (game days, as `OnSleepStart` passes it), then forget it. On 1.6.1170 a bed activation opens the Sleep menu without seating the player, so the bridge records every player `TESActivateEvent`: crosshair, Papyrus and console activations alike. A record is a bed when its base is furniture and the first furniture marker of its loaded 3D is a sleep marker, the engine's own test. Any later player activation replaces it, and loading a game clears it. Return None when there is no bed record, the reference no longer exists, the player is in another cell, or the sleep started more than 2 game minutes from the activation. The Sleep menu pauses game time, so a real sleep starts within frames. It does not check ownership; call `CanUseOwnedBed` on the result. |
| `RevertPlayerTransformation` | Request the owning vanilla transformation script's `ActuallyShiftBackIfNecessary`. Return true when no reversion is needed or the request is accepted. False is not permission to kill the player or teleport. Retry under the black hold. |
| `IsPlayerTransformationReverted` | Require loaded 3D, the recorded normal race, and the stopped transformation quest. The player alias calls `Shutdown` from `OnRaceSwitchComplete`; USSEP's reversion body can still be in its post-SetRace wait after that ownership ends. Do not wait for that body's callback when the owner has already stopped. If the body returns while the quest still runs, request its idempotent `Shutdown`. |
| `IsPlayerTransformationActive` | Return whether `PlayerWerewolfQuest` (`Skyrim.esm:02BA16`, which also runs werebear forms) or `DLC1PlayerVampireQuest` (`Dawnguard.esm:0071D0`) is running. Their change scripts disable fast travel for the whole transformation, so the controller does not count that disable as a death veto. Manbeast and Scion use these vanilla quests and add no transformation quest of their own. "Running" means what Papyrus `Quest.IsRunning` means: the quest is enabled, is not waiting on its start-up stage, and has no queued promote task. The bridge's transformation checks all use this rule, not CommonLibSSE-NG's `TESQuest::IsRunning`, which is true for every stopped quest. |
| `PreparePlayerForMove` | With `force` false, require settled physics, then release only the bridge's Paralysis contribution. With `force` true, skip the settle test and release the contribution. A race switch ends the beast knockdown without get-up, so preparation requests a zero-force human knockdown after releasing paralysis. Its normal get-up restores the engine camera. Keep ragdoll physics during both moves. |
| `FinishPlayerArrival` | Require the graph's `GetUpEnd`, loaded standing state, no paralysis, a normal first- or third-person camera, and no ragdoll or swimming. Correct swimming get-up on land with a zero-force knockdown, then wait for actual completion. The controller uses this same readiness contract in the hidden recovery cell and at the checkpoint. |
| `RequestZeroForceGetUp` | Release the bridge's Paralysis contribution and request a zero-force knockdown so the engine runs its own get-up. Clear the previous `GetUpEnd` latch first. Return false until the loaded actor can take the request. Forced arrival calls this again after a failed standing gate. It does not reveal the world or end protection. |
| `RecoverySeconds` | Return seconds since the first sample, excluding time `UI.GameIsPaused` was true. Recovery deadlines use this clock. A console, journal, or other pausing menu does not consume them. |
| `SaveGateSample` | Return `savingActive` and `savingBlocked` from one native call on the VM's current main-thread turn. A gate fails only when that sample shows ownership active and the save bit open. A later call can observe a completed reveal. |
| `IsGoldOnKillEnabled` | Return the startup value of `[Gold] bGoldOnKill`. The controller uses this only to gate kill rewards. |
| `IsIgnoredKillTarget` | Return whether the actor, its base, or its actor base is an `ignored_targets` form resolved at data load. A missing plugin skips its rows. The kill reward script pays nothing for a match. |
| `IsSkillTrainingEnabled` | Return the startup value of `[Gold] bSkillTraining`. The controller uses this to gate the post-sleep training panel. The native plugin also applies it at data load. |
| `IsStartBlocked` | Return whether controller initialization should keep waiting. A loaded start pack blocks while any of its gates is active. The Live Another Life pack waits until `ARTHLALCharGenQuest` completes, and also until MQ101 completes when that quest's stage 20 is done. With no start pack loaded, return true until MQ101 completes. A missing quest counts as not completed. |
| `IsGraveGoldEnabled` | Return the startup value of `[Gold] bGraveHoldsGold`. The controller uses this only to gate death debit and the recoverable gold ledger. |
| `IsSaveRestricted` | Return the startup value of `[Saving] bRestrictSaving`. The controller applies it at initialization and on every load. |
| `IsSavingBlocked` | Return bit 0 (`kDisableSaving`) of the player's `byCharGenFlag`. Every engine save path refuses while it is set: the Journal, quicksave, autosaves, the console `save` and script saves. |
| `IsWaitingBlocked` | Return bit 1 (`kDisableWaiting`). Every other script in the load order that blocks saving calls `Game.SetInChargen(true, true, ...)`, so this bit marks another script's save block. |
| `SetSavingBlocked` | Write only bit 0 and refuse an unblock request while native death ownership is active. Unlike `Game.SetInChargen`, leave the waiting bit unchanged. Death acceptance sets this bit natively before returning, without waiting for the controller. Reveal, abort and load cleanup release only the native-owned saving block. |
| `SaveCount` | Return how many saves this session wrote. SKSE runs the bridge's save callback only while the engine writes a save, so a refused save does not count. The controller confirms its requested saves with it. |
| `LoadGeneration` | Return a value that changes on every load and new game. It starts at a random value each session, so a script stack resumed from a save can tell that a load replaced the game it was running in. |
| `IsWorldFastTravelBlocked` | Return whether the supplied WRLD's DATA bit `0x02`, Cannot Fast Travel, is set and the world is not on the reviewed `flag_allowlist`. Return false for None. Do not inspect CELL flags or infer a block from CELL `0x04`. |
| `DomainsAt` | Return every realm domain whose worlds, cells, or locations (the place's current location and its parents) contain the reference, in the generated policy's priority order. Return an empty array for None. The generated `DomainAt` takes the first entry; `GuardDomainAt` takes the first entry whose `DomainBlocked` is true. |
| `FormAt` | Return the plugin-defined entry at an index of a FormList that no script changes, or None out of range. The generated realm policy reads its typed form pool through it instead of `FormList.GetAt`. |
| `IsReferenceAvailable` | Return false for None, disabled or deleted references, missing or deleted enable parents, and an enable-parent state that disables the child. Respect XESP's opposite-state flag. Do not inspect ownership or require furniture. Use this for ordinary checkpoint availability, including established rentals and earned braziers. Realm-exit restoration of a bed must additionally recheck `CanUseOwnedBed`. |
| `CompleteEntryConfirmation` | Validate the pending request identity and game generation. Return false for stale or duplicate responses. On Enter, retain the accepted activation without replaying it. On Turn back, discard it. |
| `ContinueEntryConfirmation` | After an accepted Enter, retain the activation until the main update can resume it with no pausing menu open. Ignore stale, cancelled, or unaccepted requests. Pick activation requires the original cell and a position within 128 units of the original position. Automatic travel requires the original world or interior cell, proximity to the current door node, and the same teleport destination. Both require a living player and an enabled, existing reference. |
| `IsEntryRequestPending` | Return whether the request is still waiting for its warning. The controller skips a late prompt for a request that already timed out. |
| `ClaimEntryPrompt` | Atomically claim a still-confirming request immediately before showing its warning. Return false after a timeout, cancellation, or an earlier claim. A claimed request never fails open into travel. |
| `RefreshEntryWarnings` | Requery attached entry references against the controller's current warning policy. Stop only this bridge's shaders when a domain has been warned or released. |
| `SetEntryShaderCandidate` | Select candidate 0 through 3 for visual review. Use -1 to restore the configured type defaults and per-reference exceptions. It does not accept entry or change warning persistence. |

All calls execute through ordinary, non-tasklet Papyrus natives. The bridge dispatches quest methods asynchronously and transfers their callback results to its main-update queue. No native call waits synchronously for Papyrus.

The normal race comes from `CompanionsHousekeepingScript.PlayerOriginalRace` for werewolves and werebears managed by `PlayerWerewolfQuest`. For vampire lords it comes from `DLC1VampireTrackingQuest.PlayerRace`. The bridge never substitutes a default Nord race or assumes that the chargen race is the correct vampire race. The vanilla change scripts remove transformation abilities, temporary perks, equipment, factions, and visual effects. Their shutdown handlers restore beast-form UI, camera controls, crime reporting, and spell preloads. Learned transformation powers and earned perks are not cured or erased.

A transformation supplied by another mod must retain the corresponding vanilla quest contract. A missing owner or recorded normal race makes the revert time out; the controller then forces arrival at the checkpoint in the current form and logs it. The controller must not use ordinary death as a transformation failure path.

Bed ownership includes `Skyrim.esm:000DB1` PlayerFaction and `Skyrim.esm:0F2073` PlayerBedOwnership through normal player membership. The current rental script assigns the rented bed to the Player ActorBase. Snapshot this result at the actual sleep start. Rental expiry during sleep must not invalidate a completed checkpoint. The caller must prove that the reference is the furniture actually slept in. The ownership query does not turn every lay marker into a bed, and it does not implement jail, quest, or worldspace safety policy.

## Controller ordering

1. Intercept a kill the engine would really deliver, engage protection and request collapse in that frame. Dispatch the controller.
2. Retry `BeginDeathProtection` for up to 5 seconds (2 seconds in water), then continue with the overlay.
3. Keep the collapse through the complete overlay. Apply the black hold before revealing another world frame.
4. Request transformation reversion and poll its completion under the black hold.
5. Poll `IsPlayerRagdollSettled`, then heal. The player has remained alive throughout.
6. Retry `PreparePlayerForMove(false)` until true, move into the recovery cell without detaching the ragdoll, and wait for standing.
7. Move to the checkpoint. Poll `FinishPlayerArrival` until true.
8. Fade the movie's black layer out only after standing and arrival succeed. End protection and restore controller-owned controls.

Every recovery wait has a safety cap. Standing waits on `GetUpEnd` and the native arrival checks, not a fixed hold. Its cap is 20 seconds of `RecoverySeconds` within a 45-second move budget. Time while a menu pauses the game, including the console and a focus-loss pause, does not count. A timeout logs its condition and attempts forced arrival under black. Forced arrival moves to the checkpoint, requests a zero-force knockdown, and retries that get-up after each failed standing gate. It does not reveal the world or end protection until the standing and camera contract passes. While protection is active, Journal and Tween Menu input is swallowed, so Escape and Tab do not open the system page or the tween menu. The console stays available. Input handling returns on every path that clears protection: reveal, load, cancellation, and a discarded record. There is no timed failsafe.

The SKSE co-save stores the owned contribution, protection state, previous killmove setting, transformation identities, attacker and damage. Only native record version 3 is supported. An unsupported version is discarded without reading its payload, and KillMove returns to its startup value rather than an untrusted saved ownership value. If the controller also has an unfinished respawn, it discards that phase and its presentation/control ownership instead of resuming it. No released build wrote the earlier records, and their mid-death actor graphs are not migrated. Current supported idle saves keep their own KillMove setting. The controller's separate old base-essential cleanup still runs outside another recovery owner's session.

## Techniques studied in Cobb's mod

| Cobb technique | Needed here | Reason and implementation |
|---|---|---|
| Native death interception | Yes | Hook only the player's KillImpl vtable slot `0x10E` and chain its previous value. Essential and protected owners retain the engine's own recovery path. |
| Killmove protection | Yes | Temporarily set the vanilla `KillMove` selection global to zero. Also reject explicit paired-idle requests involving the protected player. This temporarily disables ordinary NPC killmove selection too. It does not cancel a killmove already in progress. Begin waits for that animation before collapsing the player. |
| Decapitation prevention | Yes | Guard the player while armed or protected. Other actors retain the original function. |
| Complete ragdoll transition | Yes | Use the engine's paralysis knockdown, rather than stopping a synchronized animation halfway through. Hold the collapse with an owned temporary actor-value contribution. |
| Remove ragdoll before travel | No | Keep the original controller's intact-ragdoll move. Do not detach graph physics during recovery. |
| Swimming get-up correction | Yes | Detect swimming get-up on dry land, apply a zero-force knockdown, and wait for actual standing before revealing the world. |
| Ghost and detection cleanup | Controller-owned | Do not add a second detection override or an independent timer. The controller owns its effects and invulnerability boundaries. |
| Cleanup after missed events or load | Yes | Save the native-owned state and use explicit readiness queries. Do not rely on one animation event or a fixed sleep to certify completion. |

## Engine addresses

Each engine hook validates its own instruction prefix or call opcode and target before installation. The bridge looks up its Address Library IDs without CommonLib's fatal path, so a missing ID disables only the hook that needs it. A failed check disables only that hook. The log records the missing ID or the expected and found bytes. After the first loaded game's HUD opens, a safety message box names each unavailable feature once per process. The exact message prefix is `Elder Souls - Death:`. Message boxes do not pass through Elder Souls - UI's HUD notification filter.

| Purpose | SE ID | 1.6.1170 ID | Validated prefix |
|---|---:|---:|---|
| Actor decapitation | 36631 | 37639 | `40 53 48 83 EC 40` |
| Special idle dispatch | 38290 | 39256 | `44 89 44 24 18` |
| Player-input activation call | Not used | 40548 + `0x10D`, calls 19796 | `E8` and the resolved call target |
| Player KillImpl virtual | 261916 slot `0x10E` | 208040 slot `0x10E` | Expected target 40733; chain any existing hook |

Physics, ownership, graph access, VM dispatch, actor values, and shader controllers use CommonLibSSE-NG's Address Library bindings and runtime-aware base accessors. The shader controller's start operation uses SE ID 33961 and AE ID 34761. Entry activation uses AE-only relocations because the plugin does not support SE runtimes. Its `es-audit: ae-only` annotation lets `audit_ids.py` verify the actual call against the 1.6.1170 executable. No LE address or machine-code implementation is carried into the plugin.

## Entry confirmations

The pick hook replaces the activation call inside the player's picked-reference handler. It runs before `ActivateRef` dispatches activation scripts or default processing. A `TESActivateEvent` observer cannot provide this veto. NPC activations and calls made by scripts do not pass through this hook.

For XTEL doors, the destination is the linked door. The realm packs add audited, single-destination portal activators and Black Book bindings. Exact prospective precursors take precedence over XTEL only during their recorded quest window. Ordinary doors retain the active-domain query, so a completed Nightcaller or embassy quest does not cause a permanent entry warning.

Automatic load doors use a separate hook after Skyrim's travel eligibility checks and before its fade or travel queue. The distance callback runs on a worker thread. It checks a main-thread-built cache of guarded door handles under a short lock. A hit vetoes travel and queues the attempt for the main update. A miss keeps Skyrim's original travel path. Cell attachment, detachment, and save loading maintain the cache.

Automatic attempts use the same pending confirmation and destination policy as pick activation. Turn back leaves the player outside. Standing inside the distance threshold does not repeat the prompt; leave beyond it and approach again to retry. Enter re-resolves the door's current 3D and reruns Skyrim's original checks, with a one-use replay identity for that door.

A save load, death protection, disabled or deleted door, changed destination, or departure from the source context discards the continuation. Exterior grid-cell changes within the same world do not discard it. Engine continuation and policy-result work run through the main-update queue, not SKSE worker tasks.

`packs/*.json` lists, in slot order, every cell, worldspace and location that a realm domain tests, plus the domain keys and the WRLD-flag allow-list. A pack may also carry `start_gates`, which hold controller initialization until they clear. The slot is the index in `tools/recreate/death/domain_slots.json`, not the policy list position. `python plugins/elder-souls-death/tools/write_packs.py` writes the packs, and `test_entry_domains.py` fails when they are stale. At data load the plugin reads `Data/SKSE/Plugins/ElderSoulsDeath/*.json` in file-name order and builds one hash index (`src/DomainIndex.h`), keyed by FormID, that both the door filter and `DomainsAt` read. `DomainsAt` runs on the main thread because it reads a reference's current cell and locations. `IsWorldFastTravelBlocked` and `FormAt` remain callable from Papyrus tasklets because they read immutable form data. The generated Papyrus never calls `FormList.GetAt`, which waits for a frame per call. A door whose destination cell, worldspace, cell location or reference location (with parents) is outside the index activates at once with no Papyrus round trip; only those doors and the audited gate bindings ask the controller. Every plugin build compiles and runs `tests/DomainIndexTest.cpp` against the packs first, and a failure stops the build. If the activation hook is unavailable, the realm index still loads for the controller, but the fog's attach sink and world scan stay disabled.

The bridge calls methods on quest `Elder Souls - Death.esp:0DC56B`, bound as `ElderSouls_DeathScript`:

1. Query `EntryWarningDomain(destination)`, or `ScriptedEntryWarningDomain(destination)` for a reviewed prospective precursor.
2. Replay an unguarded result without a prompt. Otherwise call `RequestEntryConfirmation(trigger, domain, request)`.
3. The controller shows message `0EA4AE`, with "Death here is final. No fire will call you back." and **Enter** and **Turn back**.
4. The controller calls `CompleteEntryConfirmation(request, enter)`. An accepted Enter is held as the domain's pending acceptance.
5. The controller calls `ContinueEntryConfirmation(request)`.

The controller's query wraps `ElderSouls_Death_RealmPolicy.EntryWarningDomain(destination)`. Its prospective query handles the interval before an owning script sets its entry stage. Same-domain transitions and already-warned domains do not prompt again. Turn back does not mark a domain. The domain token enters the saved warned FormList only when the player arrives inside the domain, so a locked door, a failed replay or a script that stops after confirmation leaves the next attempt warned again. A pending acceptance suppresses a second prompt for 10 seconds in the cell where it was accepted. One warning box shows at a time; a concurrent request returns Turn back.

Pending acceptances are independent per domain. Confirming a nested destination does not replace consent for its source domain. Arrival consumes every confirmed domain that contains the player, even when its quest window activates alongside another domain. Arrival acceptance does not expire; only same-cell replay suppression has the 10-second limit. Loading a save clears pending acceptances.

A query that cannot be dispatched, returns no integer, or gets no answer within 3 seconds fails open. The activation proceeds and the log names the request. An unclaimed confirmation fails open after 3 seconds. The controller must claim the request immediately before showing its warning; if the timeout won that race, the warning does not appear. Claimed or accepted requests that stop making progress are cleared without travel. Open warnings and other pausing menus do not count toward the timeout.

Save loading, a new game, and death protection cancel pending native activations. Callback generations reject old policy results. The SKSE co-save also stores the highest issued request number, so a serialized old message-box stack cannot complete a newly issued request after a restart. No pending activation or native copy of the warned FormList is restored.

### Player-triggered precursors

| Entry | Player step | Interception |
|---|---|---|
| Guarded load doors | Activate the source door | Native XTEL veto and exact-argument replay. |
| Guarded automatic load doors | Walk across the source door's travel threshold | Native travel-branch veto and one-use replay through the original distance callback. |
| Direct portal activators | Activate a portal with one audited destination | Native veto. The placed-reference list is in [entry captures](entry-captures.md). Multi-destination menus are not guessed. |
| Azura's Star, shrine branch | Dialogue INFO `Skyrim.esm:093775` | `TIF__00093775` checks before stage 70. The unused `DA01PortalofSoulsScript` has no VMAD attachment in the release load order and is not overridden. |
| Azura's Star, Nelacar branch | Dialogue INFO `Skyrim.esm:092E0C`, `DA01NelacarReadyBranchTopic` | `TIF__00092E0C` confirms before stage 75 disables controls and starts Nelacar's soul-trap scene. The Malyn stage-80 choices happen inside the Star and are not overridden. |
| Pelagius's mind | Enter DA15 alias 8's trigger `Skyrim.esm:085C55` | The winning `defaultsetStageAliasScript` checks only DA15 stage 55, before setting the stage or consuming its one-shot state. Other quests retain the winning script's behavior. |
| Nightcaller memory | Drink Vaermina's Torpor in Nightcaller Temple | `DA16TorporEffectScript` checks before stage 145. Turn back refunds the consumed potion. The audited entry is a potion, not a bed. |
| Black Books | Read a placed book or a book in inventory | `DLC2BlackBookScript.OnRead` checks before disabling its linked reference or calling the book controller. Placed books also use the native veto. The quest's own Apocrypha death recovery remains unchanged. |
| VIGILANT estate | Enter exterior door `Vigilant.esm:049730` at stage 20 through 29 | The exact prospective XTEL binding warns before entering. Interior trigger `066A20` later sets stage 30 and disables `04C5C2`. Later visits use the ordinary active policy. |

The generated [per-domain coverage table](entry-coverage.md) separates first-entry paths, internal moves, moves outside guarded quest intervals, and non-player false positives. [The scripted inventory](entry-scripted.md) retains each direct move and its reviewed handling.

The following forced routes retain an on-entry notice:

| Domain | Forced route and reason |
|---|---|
| Cidhna Mine | Surrender shows a pre-entry warning with Continue only, then runs jail setup and the quest transition together in the end fragment. The dialogue already offers resisting instead of surrender. A second Turn back would strand the quest: the completed forcegreet switches to generic crime dialogue, whose jail route reaches Cidhna without starting No One Escapes Cidhna Mine. |
| G.R.I.M Reaper realm | The Reaper encounter's `OnDying` handler transports the player after the lethal combat event. It has no cancellable travel interaction. |
| VIGILANT Grand Inquisitor memory | The Inquisitor/Mara alias death sets memory stage 10. The killing hit has already resolved before the forced memory starts. |

Other scripted first entries use reviewed dialogue, item, activator, or walk-in trigger commitments. Return moves and safety resets do not prompt again. A geometry-free trigger cannot display a fog shader. The Travels topic conditions do not identify a valid speaker reference, so their script confirmations have no invented NPC shader target.

### Owning-script overrides

The repository stores only unified diffs under `scripts/patches`, plus the list-owned `ESDeathEntry` helper. `scripts/patches/manifest.json` and `scripts/patches/fragments/*.json` pin each original source and winning PEX by SHA-256. The builder checks both inputs before applying each patch into `.scratch/death-entry/source`. PEX-only inputs use a hash-pinned source export configured through `tools/local.toml`. The generated `script-overrides.json` supplies the temporary sources to the Death compiler. No upstream full source is stored in the repository.

| Sources | Original input | Compiled output |
|---|---|---|
| `ESDeathEntry.psc` | List-owned helper | `Scripts/ESDeathEntry.pex` |
| `DLC2BlackBookScript.psc` | Stock source, checked against the winning USSEP event instructions | `Scripts/DLC2BlackBookScript.pex` |
| `DA16TorporEffectScript.psc` | Stock source | `Scripts/DA16TorporEffectScript.pex` |
| `defaultsetStageAliasScript.psc` | USSEP BSA source, including its existing fixes | `Scripts/defaultsetStageAliasScript.pex` |
| `TIF__00092E0C.psc`, `TIF__00093775.psc` | Stock source and winning stock PEX | Matching names under `Scripts/` |
| Lull teleport balls, lantern, tram, upgate, foundry trigger, and travel dialogue | Winning Lull BSA source and PEX | Matching names under `Scripts/` |
| VIGILANT memory triggers, painting, and commitment dialogue; Glenmoril replay chalice and mission dialogue | Winning mod source and PEX | Matching names under `Scripts/` |
| Beyond Reach teleport menus and commitment dialogue; Relics of Hyrule's Tune of Ages | Winning mod source and PEX | Matching names under `Scripts/` |
| Pit Fighter and Travels quest-start and spectator handlers | Hash-pinned exported source of winning PEX | Matching names under `Scripts/` |
| `MS10QuestScript`, Skuldafn and embassy topics, and reviewed `defaultsetStageTrigSCRIPT` cases | Stock or winning USSEP source and PEX | Matching names under `Scripts/` |

Prepare the pinned patches with `python plugins/elder-souls-death/tools/build_script_overrides.py`. Compile through `tools/recreate/death/compile_scripts.py`, which prepares and consumes the manifest. Patched upstream sources and PEX files stay under `.scratch` or build output, never in the public source tree. Do not inline only the final MoveTo call. Confirmation must return before stage changes, scene startup, linked-reference changes, or one-shot trigger state changes.

The shared stage scripts call `ESDeathEntry.ConfirmStage` without naming other mods. Each pack's `stage_confirms` rows bind an optional trigger, a quest, a stage and a destination. Missing rows leave the original stage behavior unchanged. The native loader applies the pack's `requires` check before binding those rows. The per-mod folders keep their patched PEX under `Scripts/`; the core retains vanilla guards and the list-owned helper. Each pack JSON records the upstream PEX and patch hashes for its scripts.

### Entry shaders

The bridge tracks candidate references through `TESCellAttachDetachEvent`. It starts a shader only after the current warning query returns a guarded, unwarned domain. It stops its own effect on detach, policy release, or a successful warning. Its controller excludes these cosmetic effects from save serialization. Existing quest shaders are not stopped.

`[EntryShaders]` selects an effect shader per object type, or `0` for none. `[EntryShaderOverrides]` selects a shader for one placed `plugin:local-ID`, or `0` to exclude an object that looks wrong. Restart after INI changes.

Classic ships every type at `0`. The curator's review found the vanilla candidates not shippable: Ghost's colour comes from its gradient texture, so colour-only copies look the same, and the Ward effect is lost under portal models' own effects. The pre-entry warnings do not depend on the shaders. New entry effects belong to the first version after Classic.

| Type | Review candidate | Review index |
|---|---|---|
| Load door | `Skyrim.esm:03B6CB GhostFXShader` | 0 |
| Portal activator | `Skyrim.esm:01C858 WardFXShader` | 1 |
| Black Book | `Skyrim.esm:064D67 GhostEtherealFXShader` | 2 |
| Other reviewed precursor | `Skyrim.esm:054223 SoulTrapTargetActFXS` | 3 |

`SetEntryShaderCandidate` selects among the four configured type shaders, so a review needs the candidates above set in `[EntryShaders]` first. A trigger volume without visible 3D cannot display a shader. Inventory reads still confirm even when no placed book is visible.

`entry-review.json` is the machine-readable capture list. `entries[]` has `reference`, `destination`, `kind`, `domain`, `shader`, `capture`, `cell`, `initially_disabled`, and `source`. Its [capture table](entry-captures.md) gives each placed candidate its own capture ID. The table includes disabled/debug references as inventory evidence, not permission to enable them.

Regenerate the native packs and capture tables with `python plugins/elder-souls-death/tools/build_entries.py`. Domain and allow-list rows alone regenerate with `python plugins/elder-souls-death/tools/write_packs.py`. The input is the canonical `.scratch/death-audit` inventory, `tools/recreate/death/realm_policy.json` and `tools/recreate/death/domain_slots.json`. Curated prospective exceptions live in `entry-precursors.json`.

### In-game entry checks

DeathModFinish owns these checks. Do not launch another game instance.

1. Load a fixture before an unwarned guarded load door. Activate it. Confirm that the warning appears before the load screen or quest script changes.
2. Choose **Turn back**. Confirm that the player, quest stage, linked references, and one-shot trigger state have not changed. Activate again and confirm that the warning returns.
3. Choose **Enter**. Confirm that the original activation runs once. Save, reload, leave, and re-enter the same domain. Confirm that its warning does not return. Start another character and confirm that its warning still appears.
4. Activate the same door with an NPC and through a quest script. Confirm that neither activation is vetoed. Test an ordinary inn, a released embassy door, and Nightcaller Temple outside its memory interval.
5. Test each precursor row above, including all four Azura topic fragments, the shrine portal's two entry branches, a Black Book from inventory, and Torpor cancellation/refund.
6. Save while a confirmation is open. Reload and activate a different guarded entry. Confirm that an old response cannot mark or activate the new request. Move away while a query is pending and confirm that its replay is discarded.
7. For every row in `entry-captures.md`, load the owning quest fixture and capture that row's type default, candidates 0 through 3, and the restored -1 default. Record the capture ID, placed reference, final shader, and any exclusion. Do not approve disabled, inaccessible, or geometry-free entries from an unrelated fixture.
8. Detach and reattach each captured entry's cell. Confirm that the shader stops and returns without duplication. Accept its warning and confirm that the shader stops. Save and reload to check that no cosmetic effect is orphaned.
9. Test a later AE runtime or a controlled validation-failure fixture. Confirm that each rejected hook logs expected/found bytes, other features remain available, and one safety notice names the disabled feature after the HUD opens.

### Scripted entry test list

The table below is regenerated from the reviewed patch fragments. Each case also appears in [entry captures](entry-captures.md). These are test instructions, not in-game pass claims.

<!-- BEGIN GENERATED ENTRY TESTS -->
| Test | Entry | Steps |
|---|---|---|
| S-TIF__04038EB8 | TIF__04038EB8 | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-TIF__0403E185 | TIF__0403E185 | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-TIF__0429596E | TIF__0429596E | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-TIF__0429596F | TIF__0429596F | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_SQ_LullMorTeleportScript | _Lull_SQ_LullMorTeleportScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_ArcheronTeleportBall | _Lull_ArcheronTeleportBall | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_IdiotScript | _Lull_IdiotScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_Lull_TramScript | _Lull_TramScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-_lull_UpgateMainScript | _lull_UpgateMainScript | Use an unwarned save. Choose Turn back, compare inventory, equipment, quest stage, objective state, and usage globals; repeat and choose Enter. Verify the original move runs once, and re-entry and save/reload do not repeat the warning. |
| S-CHPelinalMemoryTriggerScript | CHPelinalMemoryTriggerScript | Walk into the memory trigger and accept its original menu. Choose Turn back at the death warning. Verify the quest is not started or advanced and the trigger stays enabled. Leave and re-enter, then accept both prompts and verify one teleport. |
| S-CHMorihausMemoryTriggerScript | CHMorihausMemoryTriggerScript | Walk into the memory trigger and accept its original menu. Choose Turn back at the death warning. Verify the quest is not started or advanced and the trigger stays enabled. Leave and re-enter, then accept both prompts and verify one teleport. |
| S-GHReplayChalice | Glenmoril replay chalices for missions 2 through 6 | Use each completed-mission chalice from an unwarned save. Decline its original menu and verify no death warning. Then select Yes and Turn back at the warning. Verify the quest stays stopped and unreset, no sleep registration occurs, and the chalice leaves BUSY. Retry Yes and Enter, then complete its original sleep-driven travel. |
| S-AoM06_TIF__0100A3DA | AoM06_TIF__0100A3DA | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-AoMqOwl_TIF__02442D7D | AoMqOwl_TIF__02442D7D | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-COqOwl_TIF__02444129 | COqOwl_TIF__02444129 | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-GhMq02_TIF__0484A21E | GhMq02_TIF__0484A21E | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-GHMq03_TIF__0494D5B5 | GHMq03_TIF__0494D5B5 | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-GHMq04_TIF__04B0D831 | GHMq04_TIF__04B0D831 | Choose the trip or mission dialogue from an unwarned save. Turn back must leave its quest stage and equipment unchanged. Repeat and Enter; continue the owning sequence and verify its dream arrival has no second warning. |
| S-Teleportarnima | Teleportarnima destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-lowerlaketeleport | lowerlaketeleport destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-outpostteleport | outpostteleport destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-teleportdividearnima | teleportdividearnima destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-teleportvalleyarnima | teleportvalleyarnima destination menu | For every offered destination, select it then Turn back at the death warning. Verify the stone state, player position, inventory and quests are unchanged. Retry and Enter. Verify one original teleport and no repeated same-domain prompt. |
| S-HyliasDenialSpell | Tune of Ages entry choice | Cast Tune of Ages outside its pocket cells and choose its travel option. Turn back must leave HyliasDenialGlobal and the return marker unchanged. Enter must run the original branch once. Test the return choice separately. |
| S-BM03_TIF__0103BC24 | BM03_TIF__0103BC24 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-CO_TIF__01066A3F | CO_TIF__01066A3F | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-CO_TIF__01066A38 | CO_TIF__01066A38 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoM09_TIF__01011B53 | AoM09_TIF__01011B53 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D0386 | AoMqGE_TIF__024D0386 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D0388 | AoMqGE_TIF__024D0388 | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D038A | AoMqGE_TIF__024D038A | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D038C | AoMqGE_TIF__024D038C | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-AoMqGE_TIF__024D038E | AoMqGE_TIF__024D038E | Choose the dialogue in its owning quest fixture. Turn back must preserve its quest stage, items, and scene state. Repeat and Enter; follow the original ending and verify no second warning on arrival. |
| S-UnslaadFirstDoor | Unslaad.esm:020129 at CrbMq01 stage15 through49 | Enter through the enabled entrance from Skyrim. Turn back must retain the quest stage and exterior position. Enter must warn before loading Unslaad; subsequent falling safety resets and later quest relocation must not prompt again. |
| S-LullSiege | TIF__0403E17F starts MQ06 stage10 | Take the portal dialogue before the siege. Turn back must leave MQ06 below10, the portal and Thalmor markers unchanged, and the player outside. Enter must perform the original siege setup once. |
| S-ARNA_TIF__042D3143 | ARNA_TIF__042D3143 quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-ARNA_TIF__04142E5F | ARNA_TIF__04142E5F quest dialogue | This line belongs to a scene that does not replay, so it shows the no-respawn notice (Continue only) instead of a Turn back choice. Verify the notice appears once before stage 30, the scene and quest continue unchanged, and no second warning appears on arrival. |
| S-ARNA_TIF__04076CCC | ARNA_TIF__04076CCC quest dialogue | This line belongs to a scene that does not replay, and the scene's own fragment also sets stage 140, so it shows the no-respawn notice (Continue only) instead of a Turn back choice. Verify the notice appears once before the Void transport, the transport runs once, and no second warning appears on arrival. |
| S-TIF__04092260 | TIF__04092260 quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-ARNA_TIF__042D312F | ARNA_TIF__042D312F quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-ARNA_TIF__0403BA04 | ARNA_TIF__0403BA04 quest dialogue | Take the dialogue before its quest stage changes. Turn back must preserve the stage, faction/equipment state, enabled references, and player location. Enter must allow the original scene, arrest, or transport once without another arrival warning. |
| S-CidhnaSurrender | TIF__000871B1 surrender during the MS01 guard ambush | Choose surrender while unwarned. Require the pre-entry warning to offer Continue only. While it is open, require ambush stage5, MS02 stopped and unchanged cell/position. Continue must run setup then stage100, start MS02 and reach Cidhna Mine with no repeated warning. Repeat with the acknowledgement open longer than ten seconds. The original resist branch remains the alternative to choosing surrender. |
| coverage-b-pit-travel | Pit Fighter and Travels, all eleven arena quest-start choices | Start unwarned at each quest-start topic: travel topics TIF__02009A03/05/07/09, 020114DB, 04012409/0B/0D, 0403CDB5 and champion topics TIF__02010418 and 0403CDB7. Choose Turn back. Verify the arena quest stays stopped, tos_ChampionRunning and other globals are unchanged, and the player and NPCs stay in place. Repeat and choose Enter. Verify preparation travel runs once. Then start a fight in another arena and verify no second warning for this shared domain. |
| coverage-b-pit-start | Pit Fighter and Travels, fights after first entry | From the preparation room after an accepted first entry, choose the normal or champion fight topic. StartArena must not prompt. EndArena, ReturnToBase, and QuitArena must not prompt. Load a pre-mod save already standing in a preparation room and confirm that the fight starts without a prompt, because the player is already inside the domain. |
| coverage-b-pit-spectator | Windhelm spectator wagers of 50, 100, and 300 gold | Start unwarned at Doorman reference quest_pitfighter.esp:0197A0. Test all three wager topics. Turn back must preserve the wager global, gold, stopped spectator quest, and player location. Enter must start the original spectator match and debit gold once. Match-end payout and return must not prompt. |
| coverage-b-boethiah | Boethiah TombPortal ArtifactsOfBoethiah.esp:0387F9 from Tamriel | At quest 003DFB stage 30, activate the enabled TombPortal from outside FFAOBBoethiahPlane. Turn back must preserve stage, cell and position, with stage 40 undone. Enter must cross into the world once. Later trigger 0387FD must run its original stage 40 without another entry prompt. |
| coverage-b-skuldafn | Odahviing ready-to-leave topic Skyrim.esm:04DE3C | At MQ303 stage 40 or 45, choose the final flight dialogue. Turn back must leave stage 50 undone, controls enabled, the player unmounted, and Odahviing unchanged. The dialogue must remain available. Enter must mount and fly once. The stage-60 teleport must not show a second warning. |
| coverage-b-japhet | Rise in the East sailor topic Skyrim.esm:06BC16 | At MS10 stage 40 or 41, speak to TransitMerc Skyrim.esm:052280 and choose departure. Turn back must preserve the quest stage, player and follower positions, Haldyn, and both ships. Enter must perform the original SetSail once and set stage 42. Return travel must not prompt. |
| coverage-b-embassy | Delphine ready-to-leave topic Skyrim.esm:0361DC and carriage seat 1070EA | At MQ201 stage 90, test Delphine's ready dialogue and direct seat activation separately. Turn back must leave stage 95 undone, preserve inventory and player controls, and not start the scene or board the carriage. Repeat both choices. Enter must take the original transport once. Confirm that Skyrim Souls' winning stage-100 script still owns inventory transfer and transport. A later released embassy visit and Alternate Start Thalmor residency must not warn. |
| coverage-b-shared-triggers | USSEP stage triggers, four VIGILANT triggers, and Beyond Reach quarry trigger | Test Vigilant.esm:03B67B at quest 038526 stage 20, 4D039F at quest 4D0376 stage 70, 442D8C at quest 4419E5 stage 40, and 4454B8 at quest 444115 stage 40. Test arnima.esm:6BD4E2 before quest 3B67E6 stage 70. Turn back must preserve quest and trigger state before each target stage. Leave and re-enter, then accept. Verify one entry and no second warning downstream. Unrelated defaultsetStageTrigSCRIPT uses must retain USSEP's prerequisite and already-done checks. |
| coverage-b-shaders | New visible entry precursors in coverage-b.json | Capture each visible precursor's fog shader before acceptance, after Turn back, and after Enter. Turn back must retain the shader and Enter must stop it. The tomb portal supplies Boethiah's visible shader; its trigger volume has no visible 3D. Review the carriage, dragon, sailor, Gerich, and Doorman independently. Keep shader exceptions only when a capture shows the shader looks wrong. |
| S-FoundryLockTrigger | _Lull_Boiling_WhistlingKingFight on WheelsOfLull.esp:2FB6F4 | Before the Whistling King trigger fires, send a follower into it first, unwarned. The warning must appear for that entry too. Turn back must leave doOnce false, both doors unlocked, controls enabled, and the boss unmoved. Walk the player in while the follower stands in the trigger and verify no second box stacks. Retry Enter; verify the original lock and boss sequence runs once. |
| S-Painting | VIGILANT act IV painting Yes choice | Select Yes then Turn back. Verify karma, quests, player position, and the painting BUSY state return unchanged. Activate it again and accept. The original Coldharbour startup must execute once. |
| S-Irkngthand | Skyrim.esm:05423B and Skyrim.esm:10DE05 before TG08B stage60 | Use each Sanctuary entrance before the Mercer encounter starts. Turn back must leave the stage below45 and the doors and scene unchanged. Enter must run the original encounter. Revisit after stage60 and verify the released domain does not warn. |
| P-Vigilant.esm:08220D | Vigilant.esm:08220D to Vigilant.esm:07FA2D | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:06F53A | Vigilant.esm:06F53A to Vigilant.esm:06CA17 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:06B546 | Vigilant.esm:06B546 to Vigilant.esm:06B549 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:05AE05 | Vigilant.esm:05AE05 to Vigilant.esm:05ADFE | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:106678 | Vigilant.esm:106678 to Vigilant.esm:13712A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:1435CA | Vigilant.esm:1435CA to Vigilant.esm:08F2F3 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:0CAA73 | Vigilant.esm:0CAA73 to Vigilant.esm:13FC5D | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:0E6A49 | Vigilant.esm:0E6A49 to Vigilant.esm:137E61 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Glenmoril.esm:0077A9 | Glenmoril.esm:0077A9 to Glenmoril.esm:008401 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:363ED1 | Vigilant.esm:363ED1 to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:020E33 | arnima.esm:020E33 to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D48 | arnima.esm:022D48 to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D4A | arnima.esm:022D4A to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D47 | arnima.esm:022D47 to arnima.esm:022D46 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:022D43 | arnima.esm:022D43 to arnima.esm:020E7E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:36718E | WheelsOfLull.esp:36718E to WheelsOfLull.esp:59186A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:25D29A | WheelsOfLull.esp:25D29A to WheelsOfLull.esp:59186A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:49E199 | WheelsOfLull.esp:49E199 to WheelsOfLull.esp:49E1A0 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:300998 | WheelsOfLull.esp:300998 to WheelsOfLull.esp:30099E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:36C34C | WheelsOfLull.esp:36C34C to WheelsOfLull.esp:30099E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:2C372C | WheelsOfLull.esp:2C372C to WheelsOfLull.esp:2C374A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2B9BAF | Vigilant.esm:2B9BAF to Vigilant.esm:2B8836 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2A5330 | Vigilant.esm:2A5330 to Vigilant.esm:292EAB | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2BC397 | Vigilant.esm:2BC397 to Vigilant.esm:2BC385 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:32622C | Vigilant.esm:32622C to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Unslaad.esm:020129 | Unslaad.esm:020129 to Unslaad.esm:020128 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:2C9AE8 | Vigilant.esm:2C9AE8 to Vigilant.esm:2C9AF5 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:033C55 | Vigilant.esm:033C55 to Vigilant.esm:034E6B | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:0DB439 | arnima.esm:0DB439 to arnima.esm:1DD65A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:000899 | WheelsOfLull.esp:000899 to WheelsOfLull.esp:3571F9 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:00089A | WheelsOfLull.esp:00089A to WheelsOfLull.esp:3571F9 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:1070EA | Skyrim.esm:1070EA to Skyrim.esm:0368C6 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:013485 | Skyrim.esm:013485 to Skyrim.esm:0368C6 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:045921 | Skyrim.esm:045921 to Skyrim.esm:04DE49 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:052280 | Skyrim.esm:052280 to Skyrim.esm:05227E | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-ArtifactsOfBoethiah.esp:0387F9 | ArtifactsOfBoethiah.esp:0387F9 to ArtifactsOfBoethiah.esp:00DD52 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-quest_pitfighter.esp:0088BA | quest_pitfighter.esp:0088BA to quest_pitfighter.esp:001519 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-quest_pitfighter.esp:0197A0 | quest_pitfighter.esp:0197A0 to quest_pitfighter.esp:001519 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:03B67B | Vigilant.esm:03B67B to Vigilant.esm:036E5D | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:4D039F | Vigilant.esm:4D039F to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:442D8C | Vigilant.esm:442D8C to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Vigilant.esm:4454B8 | Vigilant.esm:4454B8 to Vigilant.esm:081E4C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-arnima.esm:6BD4E2 | arnima.esm:6BD4E2 to arnima.esm:1DD65A | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-WheelsOfLull.esp:2FB6F4 | WheelsOfLull.esp:2FB6F4 to WheelsOfLull.esp:18AB39 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:05423B | Skyrim.esm:05423B to Skyrim.esm:054239 | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
| P-Skyrim.esm:10DE05 | Skyrim.esm:10DE05 to Skyrim.esm:0B647C | Reach this precursor through its owning quest and recorded stage window. Compare shader candidates 0 through 3, then restore -1. Choose Turn back and verify position, equipment, quest stage, and trigger state are unchanged. Retry Enter and verify one trip and no repeated domain warning. A geometry-free trigger has no shader to capture. |
<!-- END GENERATED ENTRY TESTS -->

## Settings

`Data/SKSE/Plugins/ElderSoulsDeath.ini` has independent gold, saving and death-policy switches:

```ini
[Gold]
bGoldOnKill=1
bSkillTraining=1
bGraveHoldsGold=1

[Saving]
bRestrictSaving=1

[Death]
bBlockPlayerKillmoves=1
bQuestReloadDeaths=1
```

All switches default to 1 when the file or key is absent. Set a switch to 0 to turn its feature off. Restart Skyrim after editing the file. Startup logs record the effective values. Turning all three gold switches off leaves respawn, YOU DIED, the grave's fire and light, the objective, and guarded-zone handling active. `bSkillTraining=1` sets the 15 trained skills' use multipliers to 0, the six lockpick use amounts to 0, and `iTrainingNumAllowedPerLevel` to 0, so those skills do not gain experience from use and trainers do not sell training. `bSkillTraining=0` leaves those values with the winning records, so skills gain from use and trainers sell training. The post-sleep panel stays hidden when the switch is off.


`bRestrictSaving=1` limits saving to sleep, the Elder Scroll (Break), a lit bonfire, the start of a character and the first safe spot after a jail start. With `bRestrictSaving=0`, the Journal, quicksave, the console and the game's own autosaves work as in vanilla; sleep and bonfires still set the respawn point without saving, the Elder Scroll is taken away, and saving stays blocked only during a respawn. The controller applies the switch to every loaded save, so a save made under one setting follows the current one. Saving never changes gold, training, graves or respawn, and the gold switches never change saving.

`bBlockPlayerKillmoves=1` blocks decapitation of the player while armed. It does not veto a hostile paired idle on a healthy armed player. It does not block the player's killmoves or decapitation of an NPC. An accepted death still rejects paired idles that involve the player. `bQuestReloadDeaths=1` lets the Breton Paladin's failed Mercy and Wisdom trials and VIGILANT stage 999 kill the player for their intended reload. Each exception requires a null attacker and its matching stage event within 10 seconds, consumed by the first matching kill. Merely remaining at a failed stage never changes later deaths. Both switches default to 1.

## Build and diagnostics

Run from the repository root:

```bat
python tools\re\ng_abi_lint.py plugins\elder-souls-death
python tools\re\audit_ids.py plugins\elder-souls-death
plugins\build.cmd --target elder-souls-death
```

Concurrent builds use `flock plugins/.build.lock`. The build installs the DLL and default INI to `plugins/dist/ElderSoulsDeath/SKSE/Plugins` and the declaration to `plugins/dist/ElderSoulsDeath/Scripts/Source/ESDeathNative.psc`. The death mod's script build compiles the declaration into its PEX.

`RecoverySnapshot` is a dev-only Papyrus probe. Release builds omit its implementation and registration. To enable it, run `cmake -S plugins --preset release -DES_DEATH_DIAGNOSTICS=ON` before the plugin build. Pass `--native-source plugins/dist/ElderSoulsDeath/Scripts/Source/ESDeathNative.psc` to `tools/recreate/death/compile_scripts.py` to compile the diagnostic PEX with the generated declaration. The compile manifest records that declaration's path and hash. Restore release output with `cmake -S plugins --preset release -DES_DEATH_DIAGNOSTICS=OFF` and rebuild before packaging.

Diagnostic builds also register `RecoveryProbe(removeRagdoll, releaseCollapse)`. It removes graph ragdolls or releases the native paralysis contribution independently, so a disposable-load probe can isolate those operations. It changes live player physics and must not be called outside an owned diagnostic session. Release builds omit it.

Diagnostic builds also register `TryPairedIdle` and `TryDecapitate`. Those calls exercise the paired-idle and decapitation hooks. Release builds omit both the implementation and the registration.

The standard SKSE log is `ElderSoulsDeath.log`. It records protection engagement, the first of each repeated blocked paired idle, blocked decapitation, the owned Paralysis contribution, each change in sampled ragdoll and arrival state, the race before reversion and expected normal race, quest cleanup completion, swimming correction, and every entry request that fails open. Compare those lines with the controller's phase log during in-game tests. Successful compilation is not evidence that physics or presentation has passed an in-game test.

The saved-protection check is mandatory for the controller's in-game test. Record `KillMove`, save while protection is active, reload, and finish or abort the operation. Confirm that `Restored pre-protection KillMove=<original value>` and then `Restored KillMove=<original value>` appear and ordinary killmoves work again. Then turn killmoves off in the VioLens MCM, save while idle, and reload: `KillMove` must stay 0 (runner row `killmove-setting`). These in-game checks are not performed by the plugin build.

## Reference license

DavidJCobb's [ESO Death and Resurrection repository](https://github.com/DavidJCobb/tesv-eso-death) targets Skyrim LE. Its [README license statement](https://github.com/DavidJCobb/tesv-eso-death/blob/master/README.md) puts most plugin code under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), with separate treatment for SKSE components and the author's LE engine-data notes. The license was checked before studying the implementation. This SE/AE plugin independently implements the transition techniques. It does not copy Cobb's LE source, assembly, or addresses.

The inspected references are [DeathIntercept.cpp](https://github.com/DavidJCobb/tesv-eso-death/blob/master/SKSE%20Plugin/CobbESODeath/Patches/DeathIntercept.cpp), [main.cpp](https://github.com/DavidJCobb/tesv-eso-death/blob/master/SKSE%20Plugin/CobbESODeath/main.cpp), and [ESODeathEffectScriptSpawnReqs.psc](https://github.com/DavidJCobb/tesv-eso-death/blob/master/Release/scripts/source/ESODeathEffectScriptSpawnReqs.psc).
