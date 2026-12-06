# Elder Souls - Death

Elder Souls - Death replaces ordinary death with a return to your last safe checkpoint. Gold replaces Souls for recovery and skill training.

[Read the HTML guide](docs/index.html) in a browser, or download it for offline reading. This README is the text reference.

## When you die

1. Your character collapses and the **YOU DIED** title appears over the scene.
2. The screen turns black while the mod places your grave, restores health, and returns you to your checkpoint.
3. The world returns only after your character is standing and the camera is ready. Saving, the Journal, and the Tween menu stay blocked during recovery. The console remains available.

The grave holds the gold you carried at death. Follow its compass or map marker and the **Recover your lost gold** objective. Activate the grave to recover the gold once. A second ordinary death moves the same grave and replaces its recoverable gold. The old amount is lost.

The tombstone has a pale, soul-tinted fire and a matching 200-unit point light. There is no sky beam. The grave uses nearby navmesh. If water or a large height correction makes that position unsuitable, the mod can use your last dry, grounded position in the same area. A notification identifies that fallback.

An uninterrupted sleep in an owned, rented, or qualifying faction bed sets your checkpoint. Unowned beds and dungeon beds do not qualify, unless the location is also a player home. Ownership is recorded when sleep starts, so a rental that expires during sleep does not invalidate that checkpoint.

A new character receives a checkpoint after reaching safety. The vanilla Helgen start waits until you escape Helgen. Until a checkpoint exists, death reloads a save. See [Supported mods](#supported-mods) for alternate-start rules.

Werewolf and vampire lord deaths use their owning transformation scripts to return you to normal form under black. Learned powers and perks remain. A reversion failure does not deliberately kill you. Recovery attempts arrival in the current form instead.

## Guarded realms and entry warnings

Some places cannot safely return you to an outside bed. In a guarded place, death uses Skyrim's ordinary death and reload without replacing your previous grave. A quest's temporary fast-travel block can also prevent respawn. The transformation quests' own fast-travel block is excluded.

### Which places are guarded

The policy checks individual worlds, cells, locations, quest stages, and locked exits. A guarded realm can be a small interior or a temporary quest interval, not an entire map.

The installed [core pack](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/core.json) covers these places in Skyrim and its official DLC:

| Content | Guarded places or intervals |
|---|---|
| Skyrim | Azura's Star, Pelagius's mind, Nightcaller Temple, Skuldafn, Sovngarde and the Hall of Valor, Japhet's Folly, the Thalmor Embassy, Irkngthand, and Cidhna Mine. Some guards apply only during quest intervals. |
| Dawnguard | The Soul Cairn and its guarded interiors. |
| Dragonborn | Apocrypha warns on Black Book entry, but the Black Book quest keeps its own death recovery. |
| Other guards | Jail locations and reviewed prison cells, plus worlds with the no-fast-travel flag unless explicitly allowed. |

Brawls and the Companions rampage retain their own recovery where applicable. Sovngarde has no local respawn.

The [realm policy](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/realm_policy.json) and [guard policy](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/guard_policy.json) define the exact conditions. Mod-specific realms and exceptions appear under [Supported mods](#supported-mods).

### Enter or Turn back

Before an unwarned guarded door or audited portal takes you through, the mod asks:

> Death here is final. No fire will call you back.

Choose **Enter** to continue the original interaction once. Choose **Turn back** to stay outside. Cancellation preserves the quest stage, inventory, equipment, linked references, and one-shot trigger state. The Nightcaller potion is refunded if you turn back. Patched dialogue remains available for another attempt.

Automatic doors show the same choice before travel. After **Turn back**, walk out of the door's activation range and approach again. Standing on its threshold does not repeat the prompt.

Scripted trips warn at the player decision that starts the trip. These include dialogue, Black Book reads, potions, transport menus, and reviewed walk-in triggers. The patches stop before the original quest or travel changes, not merely before the final teleport.

Warnings are remembered per domain after you actually arrive, not merely after you press **Enter**. A locked door or cancelled continuation does not consume the warning. Nested domains retain separate confirmations. Returning within an already warned domain does not repeat its warning.

### Acknowledgements without Turn back

Where turning back would strand a quest, the warning offers **Continue** only. This acknowledgement informs you before travel, then lets the committed quest action finish. An accepted acknowledgement does not add another notice on arrival.

### After-arrival notices

If a guarded journey has no earlier interception, the mod shows a **Continue** notice after arrival. This notice cannot undo the journey. The realm's death rules still apply. A new integration can rely on this notice until its scripted entry has a safe pre-entry warning.

Entry effect shaders default to off. Doors and portals do not need a glow to show their warning. The grave's fire and light are separate and remain enabled.

## Supported mods

Each page lists the shipped pack's realms, entry handling, and special rules. Packs without named realms can still supply prison guards, recovery owners, start rules, or world-flag exceptions. A pack loads only when all its required plugins are active.

<!-- BEGIN GENERATED SUPPORTED MODS -->
| Mod and integration notes | Pack scope |
|---|---|
| [Alternate Start - Live Another Life](docs/mods/lal.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/272) | No named realms. Initialization gates. |
| [Alternate Start - New Beginnings](docs/mods/new-beginnings.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/4939) | No named realms. |
| [Artifacts - The Tournament of the Ten Bloods](docs/mods/artifactsofboethiah.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/15264) | 1 named realm. |
| [Beyond Reach](docs/mods/arnima.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/3008) | 3 named realms. Prison cells that block ordinary respawn. |
| [Faction - Pit Fighter and Travels](docs/mods/pit-fighter.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/22513) | 1 named realm. |
| [Forgotten Dungeons](docs/mods/forgotten-dungeonssse.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/449) | No named realms. Worlds exempt from the no-fast-travel-flag guard. |
| [G.R.I.M](docs/mods/grimmerreaper.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/41816) | 1 named realm. |
| [GLENMORIL](docs/mods/glenmoril.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/32998) | 3 named realms. |
| [Hammet's Dungeon Packs](docs/mods/hammetdungeons.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/12186) | No named realms. Prison cells that block ordinary respawn; Worlds exempt from the no-fast-travel-flag guard. |
| [Land of Vominheim](docs/mods/vominheim.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/31472) | No named realms. Worlds exempt from the no-fast-travel-flag guard. |
| [Lucien](docs/mods/lucien.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/20035) | 1 named realm. Prison cells that block ordinary respawn. |
| [Obscure's College of Winterhold](docs/mods/college.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/20514) | No named realms. Quest recovery owners. |
| [Relics of Hyrule](docs/mods/relicsofhyruledragonborn.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/12244) | 1 named realm. |
| [Skyrim Underground](docs/mods/akskyrimunderground.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/131) | No named realms. Prison cells that block ordinary respawn. |
| [Teldryn Serious](docs/mods/tsr-teldrynserious.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/5541) | 1 named realm. |
| [The Tools of Kagrenac](docs/mods/tools-of-kagrenac.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/14168) | 2 named realms. |
| [The Wheels of Lull](docs/mods/wheelsoflull.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/748) | 2 named realms. Prison cells that block ordinary respawn. |
| [UNSLAAD](docs/mods/unslaad.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/11789) | 1 named realm. |
| [VIGILANT](docs/mods/vigilant.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/11849) | 24 named realms. Prison cells that block ordinary respawn; Worlds exempt from the no-fast-travel-flag guard. |
| [Wyrmstooth](docs/mods/wyrmstooth.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/45565) | No named realms. Prison cells that block ordinary respawn; Worlds exempt from the no-fast-travel-flag guard. |
<!-- END GENERATED SUPPORTED MODS -->

## Training and saving

After uninterrupted sleep, the training panel lists all 18 skills. Add or remove pending ranks, review the gold total, then choose **Confirm** or **Cancel**. Each rank increases the next price. Only ranks actually gained cost gold. Cancel and Escape spend nothing.

With the default save restriction, sleep saves after updating the checkpoint. Interrupted sleep does neither. The Elder Scroll (Break) saves where you stand and is consumed only after a successful save. Combat, jumping or falling, and another script's save block prevent its use and leave the scroll intact. A failed save also leaves the scroll intact and shows a notice.

A missing scroll returns about every 15 minutes of play and after uninterrupted sleep. The mod also saves at character initialization, at the first safe checkpoint after a deferred start, and at a successfully lit checkpoint brazier. These are numbered saves, not quicksaves. Loading a sleep save reopens training, which you can dismiss without buying anything.

## Settings

Edit `Data/SKSE/Plugins/ElderSoulsDeath.ini` in the winning mod, then restart Skyrim. The tracked defaults are in [ElderSoulsDeath.ini](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/ElderSoulsDeath.ini). The installer replaces stale settings with that file.

| Section and key | Default | Effect |
|---|---|---|
| `[Gold] bGoldOnKill` | `1` | Award gold for qualifying kills. Set `0` to stop these rewards. |
| `[Gold] bSkillTraining` | `1` | Use gold-based training after sleep. Set `0` to hide the panel and leave skill-use gains and trainer limits to the winning load-order records. |
| `[Gold] bGraveHoldsGold` | `1` | Lose carried gold on ordinary death and recover it at the grave. Set `0` to keep the gold. |
| `[Saving] bRestrictSaving` | `1` | Limit saving to the mod's save routes. Set `0` for vanilla saving outside recovery. Sleep and bonfires still set checkpoints but do not save, and the scroll is removed. |
| `[Death] bBlockPlayerKillmoves` | `1` | Block player decapitation while the death system is armed. This does not block your killmoves against NPCs or hostile paired idles against a healthy player. Accepted deaths still reject paired idles involving you. |
| `[Death] bQuestReloadDeaths` | `1` | Preserve supported quests' deliberate reload deaths. Each requires the matching recent stage event and a null attacker. See the per-mod notes. |
| `[EntryShaders] Door` | `0` | Load-door shaders default to off. |
| `[EntryShaders] Portal` | `0` | Portal shaders default to off. |
| `[EntryShaders] Book` | `0` | Black Book shaders default to off. |
| `[EntryShaders] Precursor` | `0` | Other entry shaders default to off. |
| `[EntryShaderOverrides]` | Empty | Optional placed-reference overrides. Use `Plugin.esp:LOCALID=ShaderPlugin.esm:LOCALID`, or `=0` to exclude that reference. |

The six boolean switches default to `1` when absent. Shader values accept an effect shader's `plugin:local-ID` or `0`. The shipped shader values are all `0`.

Turning all three gold switches off leaves respawn, YOU DIED, the grave's fire and light, its objective, and guarded-realm handling active. Saving is independent. While training is enabled, the mod suppresses use gains for its trained skills and disables ordinary trainer purchases. Turning training off restores the active load order's rules rather than invented replacement values.

## Requirements and compatibility

Elder Souls - Death requires Skyrim runtime **1.6.1170** and **SKSE 2.2.8**, with matching SKSE scripts and Address Library data. The plugin rejects runtimes older than 1.6.1170. Later runtimes are not tested. Skyrim 1.5.x and VR are not supported.

Install the complete generated Death mod, not the DLL alone. The controller needs SKSE and Papyrus Extender declarations at compile time and their matching installed scripts at runtime. The training movie needs Dear Diary resources. Optional record packs need their masters. Missing-mod packs are skipped by their `requires` rules.

Essential and protected recovery owners keep the engine's recovery path. Transformations from other mods must keep the corresponding vanilla transformation quest and recorded normal-race contract. The plugin does not assume a default race.

Death protection temporarily suppresses the global KillMove selector, which also prevents ordinary NPC-on-NPC killmoves during recovery. It restores the prior value afterward. An idle save retains its own VioLens setting. Unsupported native death records from unreleased builds are discarded, not migrated.

Each hook validates its own address and instruction boundary. A rejected hook disables its feature and logs the failure. Core hook failures produce an **Elder Souls - Death:** safety message after the HUD opens. If death interception is unavailable, deaths use Skyrim's normal reload. The automatic-door hook has separate validation and logging; its failure does not remove picked-door interception.

## Known hypothetical problems

These are theoretical timing cases found by reading the code, not problems anyone has run into. None of them appeared in testing, which included real walks through every kind of guarded door and portal and repeated death, recovery and load checks. Each one needs two things to happen within the same fraction of a second, or a broken installation.

If one did happen, it is harmless. At worst a warning appears in a different form, appears twice, or a door needs a second press. None of them can crash the game, block a quest, lose items or gold, or damage a save.

| What you might see | Why it is harmless | What it takes |
|---|---|---|
| No arrival reminder after a realm entry. | You already chose **Enter**. The realm's death rules still apply; only the reminder is missing. | Saving or loading in the same instant you confirm an entry. |
| An old warning box reappears after a load. | Answer it as usual. Travel only happens through the door or portal you actually use. | Loading a save made while a warning was open, then opening another warning straight away. |
| An automatic door shows the after-arrival **Continue** notice instead of **Enter** or **Turn back**. | This is the same notice the mod showed before the pre-entry choice existed. You are where **Enter** would have taken you. | Walking through the door while the area around it is still loading. |
| Two warning boxes at once. | Answer both. Each applies to its own entry. | A quest's realm warning and a door warning in the same instant. |
| A late warning for a door you already left, and accepting it does nothing. | The old travel is discarded, so nothing moves you. | Fast travelling within a fraction of a second of touching a guarded door. |
| A second guarded door does nothing while another warning is open. | This is the one-prompt-at-a-time design. Press the door again after the first warning closes. | Using a second guarded door while a warning is pending. |
| A guarded door cancels without a message. | Nothing changes in your game. Reinstalling the mod restores the warning. | A damaged or mismatched installation of the mod. |
| An extra arrival notice for an unfamiliar destination. | Press **Continue**. It is a safety reminder, not a block. | An incomplete integration for a third-party mod. |

## Supporting another mod

You do not need a pack for every mod. Review mods that add places, travel, character starts, special recovery, transformations, or actors that should not award kill gold.

### Check what the mod adds

1. Open the mod and its required masters in xEdit. Review the winning records, including patches later in your load order.
2. Find its `WRLD`, interior `CELL`, and `LCTN` records. Follow each cell's location and the location's parent chain. A domain can cover a world, a location and its descendants, or specific cells.
3. Follow placed doors' `XTEL` destinations in both directions. Check locks, disabled references, and enable parents. Include automatic doors that travel without an activation key.
4. Inspect `VMAD` attachments and properties on portals, books, trigger volumes, quests, and dialogue fragments. Trace the owning scripts for `MoveTo`, stage changes, and scenes that transport the player.
5. Review new start quests, player recovery aliases, summons or other excluded kill targets, and transformation scripts.

A guarded realm is a reviewed place or quest interval where returning to an outside checkpoint would bypass a lock, escape a prison, or break a scene. Death there uses ordinary reload instead of respawn, unless an existing quest owns recovery. A new dungeon or worldspace is not automatically such a realm. Establish whether the player has a usable return route, not merely a linked door or parent world.

In xEdit, WRLD DATA `0x02` means "Can't Fast Travel". It is a reason to investigate, not a complete realm detector. CELL DATA `0x0004` means "Can Travel From Here", not "locked". A disabled door, a debug room, or a one-way entrance does not prove a usable return path. The [integration review rules](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/README.md#integrating-a-new-mod) describe these checks.

The [per-mod pages](#supported-mods) show the shipped policies and entry routes. Use file-local IDs with their owning plugins, not another profile's load-order prefix.

### Choose JSON rules or a full integration

For a JSON-only change, use the [pack field reference and minimal example](docs/packs.md). You can add unsafe interior cells, ignored kill targets, world-flag exceptions, start gates, and entry bindings into existing generated domains without compiling anything. Ordinary load doors, including automatic doors, use their teleport destinations to find those domains.

You can replace an existing domain's JSON policy or extend its forms, but do not add the same key in a second pack. Preserve its assigned slot and other rules. Install the JSON as `Data/SKSE/Plugins/ElderSoulsDeath/<id>.json` in its own mod folder above the core. Files load in filename order. All `requires` plugins must be active. Missing requirements skip the pack, and duplicate domain keys reject the later pack.

A new named realm needs more than JSON in the current release. The generated policy script and plugin records must supply its key, slot, count, and warning token. Adding JSON alone can leave native entry confirmation without its required token and cancel the interaction. A player can write a cell, target, flag, start, or existing-domain rule alone. Adding a new named realm requires the repository build tools and the Creation Kit Papyrus compiler, but no DLL rebuild. Runtime addition of new named realms is planned, without a promised version.

Script patches and `stage_confirms` are optional for script-driven travel. They add the pre-entry **Enter** or **Turn back** choice. Without them, the death system still works. Arrival in an unwarned, defined guarded realm shows the after-arrival **Continue** notice, and the realm's death rules apply. An undefined area is treated as ordinary ground unless another guard applies, such as a jail cell, a no-fast-travel world flag, or disabled fast-travel controls. Arrival detection runs on location changes and periodic updates, not only door activation. See the [player alias](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/src/ElderSouls_Death_PlayerAliasScript.psc) and the controller's [arrival observation](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/src/ElderSouls_DeathScript.psc#L421-L477) and [notice logic](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/src/ElderSouls_DeathScript.psc#L573-L632).

For a pre-entry choice on script-driven travel, put the confirmation before the first quest, inventory, equipment, or one-shot trigger change. A JSON gate cannot interrupt every `MoveTo` call or undo an already committed scene. A `stage_confirms` row works only when the owning script already calls `ESDeathEntry.ConfirmStage`. If a scene has no safe cancellation point, use an acknowledgement rather than a false Turn back choice.

For a repository integration, update the canonical [realm policy](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/realm_policy.json), [guard policy](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/guard_policy.json), or [ignored targets](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/ignored_targets.json), as applicable. Keep the saved slot table append-only. Then use these tools:

- [write_packs.py](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/tools/write_packs.py) writes the per-mod JSON from canonical policy and saved slots.
- [build_entries.py](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/tools/build_entries.py) reads the audit inventory and reviewed precursors. It regenerates gate bindings, entry inventories, and test cases. It does not create arbitrary safe script patches.
- [Script patch manifests](https://github.com/jdsmith2816/eldersouls/tree/main/plugins/elder-souls-death/scripts/patches) pin original sources and winning PEX inputs by SHA-256. Keep patches here, not full third-party sources. The [override builder](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/tools/build_script_overrides.py) checks the pins and prepares patched sources under `.scratch/death-entry`.
- [compile_scripts.py](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/compile_scripts.py) generates the policy script and uses the Creation Kit Papyrus compiler. It needs configured local tools, the pinned mod inputs, SKSE declarations, and Papyrus Extender declarations. It checks that compiled patches retain their entry calls.
- [The build and install guide](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/README.md#build-and-install) covers record generation and installation. The installer separates each pack's JSON, patched PEX, and applicable records or voices from the core.

Do not use `ignored_targets` to disable a mod's gameplay. Those forms only exclude matching actors or bases from kill-gold rewards. A start gate only delays initialization. New Statue of Mara warnings need generated dialogue and voice records.

There is no JSON field for a new transformation system. The current [native recovery code](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/main.cpp#L540-L615) uses the vanilla werewolf or vampire-lord change quest and its recorded normal race. Check that a transformation overhaul preserves that contract. A different recovery contract needs implementation work, not an invented pack field.

### Verify your pack

1. Enable the pack and its required plugins in a disposable test profile. Restart Skyrim.
2. Read `ElderSoulsDeath.log`. Check the [pack messages](docs/packs.md#log-messages) for skipped requirements, parser errors, duplicate keys, and unresolved forms. There is no per-pack success line. Compare the binding and policy totals with your expected rules.
3. For a route with a pre-entry warning, approach the door or portal from an unwarned save through its normal quest route. Choose **Turn back**. Confirm that your position, quest stages, items, equipment, and one-shot trigger state remain unchanged.
4. Retry and choose **Enter**. Confirm that the original journey runs once. After actual arrival, confirm that no second notice appears. Revisit and reload to check warning persistence. For an automatic door, leave its activation range before retrying.
5. For a scripted route without pre-entry interception, travel normally. Confirm the after-arrival **Continue** notice and guarded death behavior instead of expecting a cancellable prompt.
6. Test death inside the guarded interval and after every release branch. Confirm ordinary reload inside, the expected recovery outside, and an unchanged previous grave for guarded deaths. Test any quest-owned recovery separately.
7. Audit automatic doors against the installed profile and its winning pack files.

Run the automatic-door audit from the repository root:

```text
	python tools/recreate/death/audit_automatic_doors.py <automatic-doors.json> --out <report.json>
```

The [audit](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/audit_automatic_doors.py) takes an existing automatic-door inventory. It does not discover that inventory for you. The inventory has an `automatic` array whose rows name `reference`, `base`, and `entries`, with a `destination` in each entry. Use records from the same profile.

The audit uses `1. Elder Souls` in the selected instance, not the profile currently open in MO2. `ES_MO2` selects another instance. For a differently named profile, adapt the local audit's [profile configuration](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/scan/config.py) before running it. Review `uncovered_guarded` in the report. A covered door has static native-cache eligibility, not proof that its quest route, attachment timing, or warning works in game.

### Request official support

[Open a GitHub issue on jdsmith2816/eldersouls](https://github.com/jdsmith2816/eldersouls/issues/new). Include the mod's Nexus link and the realms it adds. Name the doors, portals, quest journeys, or start options that need review. If you have them, include the owning plugin, local FormIDs, quest stages, and the Enter, Turn back, arrival, or death result you observed.

## Maintainer reference

### Architecture and thread ownership

| Component | Responsibility and execution |
|---|---|
| `src/main.cpp` | Player `KillImpl` vtable interception before death or bleedout, paralysis contribution, decapitation and paired-idle guards, bed activation records, save ownership, recovery-menu input blocking, transformation recovery, and SKSE serialization. The kill hook chains the previous virtual target. |
| `src/DeathPresentation.cpp` | Independent noninteractive Scaleform death menu, title and black layers, and completion acknowledgement. |
| `src/EntryWarnings.cpp` | Picked activation veto before `ActivateRef`, automatic-door veto after travel eligibility but before fade/travel, request identities, cache, policy callbacks, and optional shaders. The automatic distance callback runs on a worker thread and reads a locked main-thread-built door cache. |
| `../common/include/MainThreadQueue.h` | Locked task handoff drained by the hooked main update. Policy callbacks and worker attach events queue engine work here. Continuations run on the main thread after pausing menus close, not in SKSE worker tasks. |
| `src/StageConfirms.cpp` and `PackLoader.h` | Pack-owned bindings for shared stage scripts and native policy loading. `DomainIndex.h` gives entry filtering and `DomainsAt` the same FormID index. |
| `../../tools/recreate/death/src/ElderSouls_DeathScript.psc` | Gold ledger, grave claim, checkpoint stack, training, save rules, warning persistence, and respawn phases. The forced player alias forwards load and location events. |

Papyrus declarations live in [ESDeathNative.psc](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/Source/ESDeathNative.psc). They are ordinary non-tasklet natives, but confirmation callbacks can still arrive on workers. Request natives lock their state and queue engine work. No native call waits synchronously for Papyrus.

The controller records six phases: idle, capture, title, grave placement, hidden-cell recovery, and checkpoint arrival. During recovery, it reverts transformations, heals, and moves the intact ragdoll to a hidden cell. It waits for get-up before the checkpoint move. Destination cell, distance, loaded 3D, `GetUpEnd`, standing state, and camera checks gate reveal. The fast OAR get-up condition runs only under acknowledged opaque black. Load, cancellation, and timeout clear that condition. The controller does not change the game's time multiplier. Pause-aware deadlines attempt forced arrival under black instead of revealing an unfinished recovery.

Entry requests move through Querying, Confirming, PromptClaimed, Accepted, and Resuming. Unanswered queries and unclaimed prompts fail open after three unpaused seconds. A claimed prompt never times out into travel. Load generations and request IDs reject stale callbacks. Save loading and death cancel pending native travel. Consent is stored per domain and becomes a saved warning only on arrival.

Key 1.6.1170 hook sites are the player KillImpl virtual at vtable ID `208040`, slot `0x10E`, expected target `40733`; decapitation ID `37639`; paired-idle ID `39256`; picked activation ID `40548 + 0x10D`, calling `19796`; and automatic travel ID `17933 + 0x117`, with its checked call to `19846`. The shared update hook uses `36564 + 0x3E`. Consult the actual signature checks before a runtime update.

The implementation review also recorded concerns about unaligned instruction reads, secondary logging failures, and additional signature coverage. They have no normal player trigger on the supported runtime. The proposed automatic-door distance defect was rejected against the audited distance controller; it is not an accepted problem.

### Packs and script generation

The canonical inputs are `realm_policy.json`, `guard_policy.json`, and the append-only `domain_slots.json` under `tools/recreate/death`. Do not reorder or reuse saved domain slots. Reviewed entry inputs include `entry-precursors.json`, patch-fragment metadata, and the audit inventory under `.scratch/death-audit`.

`packs/*.json` carries per-mod domains, requirements, start gates, entry bindings, stage confirmations, ignored kill targets, script pins, and flag exceptions. At data load the native loader reads `Data/SKSE/Plugins/ElderSoulsDeath/*.json` in filename order. Missing requirements skip a pack; duplicate domain keys are rejected.

Run these generators from the repository root:

```text
	python plugins/elder-souls-death/tools/write_packs.py
	python plugins/elder-souls-death/tools/build_entries.py
	python plugins/elder-souls-death/tools/build_script_overrides.py
```

Regenerate the Supported mods tables and per-mod pages after changing a pack or entry inventory:

```text
	python plugins/elder-souls-death/tools/write_pack_docs.py
	python plugins/elder-souls-death/tools/write_pack_docs.py --check
```

The documentation generator reads shipped packs, realm names, entry coverage, and the small [notes file](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/docs/pack-notes.json). `--check` fails when a generated page or index table is stale. Every named realm needs an explicit, spoiler-free `public_realms` label. Only those labels, general entry types, and warning types appear in the public table. Source names, quest stages, FormIDs, exact transitions, and special notes stay inside the closed **Spoilers and maintainer detail** block.

`write_packs.py` regenerates policy rows. `build_entries.py` also regenerates entry bindings, inventories, and the test appendix below. Script patches live under `scripts/patches`, not as full third-party sources. Their manifests pin original sources and winning PEX files by SHA-256. The override builder verifies inputs and stages patched sources under `.scratch/death-entry`. The compiler prioritizes each selected source and rejects PEX files missing required entry calls.

The installer puts the core DLL, plugin, owned scripts, vanilla guards, movies, and repaired grave mesh in `Elder Souls - Death`. Each integration gets `Elder Souls - Death - <pack-id>` with its JSON, patched PEX, and applicable records or voices. A PSC ships only when the original mod or Creation Kit shipped its source. PEX-only source exports remain private build inputs. The installer stages the same folders under `.scratch/death-fix/mods` and enables matching packs above the core.

### Build only the death target

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root:

```bat
	cmake -S plugins --preset release -DES_DEATH_DIAGNOSTICS=OFF
	cmake --build plugins/build --target elder-souls-death
	cmake --install plugins/build/elder-souls-death --prefix plugins/dist
```

Do not use `plugins/build.cmd`. Its install step processes all plugins. If another native build is running, serialize access with the repository's `plugins/.build.lock`.

The scoped install writes `plugins/dist/ElderSoulsDeath`, including the DLL, default INI, and generated native declaration. Diagnostic builds add mutable development probes and must not ship.

For the generated scripts, records, and movies, configure `steam_game` in `tools/local.toml` and provide the required pinned input archives. Follow the [death build and install guide](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/README.md#build-and-install). The normal sequence is:

```text
	python tools/recreate/death/compile_scripts.py
	python tools/recreate/death/build_plugin.py
	python tools/recreate/death/build_menu.py --ffdec <ffdec.jar> --export .scratch/death-fix/menu-export
	node tools/recreate/death/verify_menu.cjs .scratch/death-fix/menu-export/scripts/frame_1/DoAction.as
	python tools/recreate/death/build_screen.py --ffdec <ffdec.jar> --stage .scratch/death-fix/screen
	python tools/recreate/death/verify.py
```

### Install and verify

1. Close the selected MO2 instance and its Skyrim through the repository's lane tool. Do not replace files in a running instance.
2. Run `python tools/recreate/death/install.py`. The installer verifies the stage before replacing files, backs up replaced files under `.scratch/death-fix/original`, and writes `.scratch/death-fix/installed.json` with hashes and retired paths. It replaces paths atomically rather than modifying shared hardlinks.
3. Check that the intended profile enables the core and matching packs. Optional plugins must have their masters. Keep the DLL, compiled controller, pack JSON, and generated records from the same build.
4. Run `python tools/recreate/death/verify.py` and `python tools/check_paths.py`. For changes to registered fixes, run `python tools/upgrade/fixes.py check`.
5. In a coordinated disposable game session, verify actual death, black hold, standing reveal, grave recovery, and a second death. Test entry cancellation and acceptance through real interactions, including an automatic door. Check that cancellation preserves quest state and arrival does not repeat accepted warnings.

The native log is `ElderSoulsDeath.log`. Compare its hook failures, recovery states, and fail-open entries with the controller's `[Elder Souls Death]` Papyrus lines. Static verification does not prove rendering, physics, or event timing.

Tests live in `plugins/elder-souls-death/tests`, `plugins/elder-souls-death/tools/test_write_packs.py`, and `tools/recreate/death/test_*.py`. The death target runs its native domain, bed, quest, start-gate, and policy tests as build dependencies. The compiled-PEX regressions include `test_entry_acceptances.py` and `test_entry_prompt_claim.py`. `verify.py` checks records, bindings, source hashes, model paths, and repeatable regeneration.

The [runtime test guide](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/README.md#runtime-evidence) covers fixtures, one-row commands, retained logs, and screenshots. The [capture list](entry-captures.md) and [scripted entry inventory](entry-scripted.md) are test plans, not proof that every route passed. The [new-mod integration guide](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/README.md#integrating-a-new-mod) explains the audit and policy review.

### Credits and evidence

The YOU DIED lettering comes from [You Died SE](https://www.nexusmods.com/skyrimspecialedition/mods/22463) by PhysicsFish, optional Soulsborne Replacer file 77757, with lettering by butidigress. The movie embeds the pinned transparent art. Wabbajack still acquires its source archive. Original art is not stored in this public source tree.

The death-only get-up clips are retimed from [D13 Faster GET UP STAND UP animation](https://www.nexusmods.com/skyrimspecialedition/mods/5890) by DarkAngel13, with the Skyrim Special Edition conversion by Argonil. Wabbajack downloads the original archive and creates binary patches for `Elder Souls - Death - Recovery Animations`. Modified clips are not stored in this public source tree or uploaded as release assets.

DavidJCobb's [ESO Death and Resurrection](https://github.com/DavidJCobb/tesv-eso-death) informed the death-interception, killmove, ragdoll, swimming-recovery, and cleanup techniques. Its README places most plugin code under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), with separate terms for SKSE components and engine-data notes. This plugin independently implements the techniques without copying its LE source, assembly, or addresses. Third-party script patches retain the owning mods' behavior outside the reviewed entry changes.

Current behavior is defined by the source and [fix registry](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml). [Issue #228](https://github.com/jdsmith2816/eldersouls/issues/228) records decisions and corrections, including faster recovery, death-only get-up clips, entry shaders defaulting to off, the soul-tinted grave, Cidhna's acknowledgement, and automatic-door warnings. New entry effects remain proposals.

### Generated entry test appendix

<details>
<summary>Spoilers and maintainer detail</summary>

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

</details>
