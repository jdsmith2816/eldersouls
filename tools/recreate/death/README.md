# Elder Souls death and training update

The goal is to fix issue [#228](https://github.com/jdsmith2816/eldersouls/issues/228) without changing the gold or skill-price constants.

## Build and install

Run these commands from the repository root. Set `steam_game` in `tools/local.toml`. Build the native companion with `plugins/build.cmd --target elder-souls-death`. The Papyrus compiler uses the configured Creation Kit compiler, the reconstructed stock declarations, the installed SKSE and Papyrus Extender declarations, and the native companion's `ESDeathNative.psc`.

```text
python tools/recreate/death/compile_scripts.py
python tools/recreate/death/build_plugin.py
python tools/recreate/death/build_menu.py --ffdec <ffdec.jar> --export .scratch/death-fix/menu-export
node tools/recreate/death/verify_menu.cjs .scratch/death-fix/menu-export/scripts/frame_1/DoAction.as
python tools/recreate/death/build_screen.py --ffdec <ffdec.jar> --stage .scratch/death-fix/screen
python tools/recreate/death/verify.py
```

`verify.py` checks the generated plugin, its typed references, compiled property declarations, aliases, objective, model paths, source hashes, and byte-identical regeneration. The menu check runs the exported compiled AS2 decisions. Neither check proves game rendering or Papyrus event timing.

The compiler selects each patched source before the stock declarations. It rejects a compiled script that lacks the source's `ESDeathEntry` calls, even if the Creation Kit compiler reports success.

When the instance is free, close it through `tools/dev/lane.py`. Install the staged files with this command.

```text
python tools/recreate/death/install.py
```

The installer refuses while the destination MO2 instance or its Skyrim runs. It verifies the artifacts before replacing their paths atomically and preserves replaced files in `.scratch/death-fix/original`. This leaves an independently deployed flat lane's hardlinks unchanged; it does not redeploy that lane. It retires unused token scripts, old magic-effect death handlers, `DeathMarker.new.nif`, and the original `DeathMarker.nif` gravestone. Saves from the essential-bleedout controller migrate their base essential flag once on load, outside another recovery owner's session.

The canonical Papyrus and movie sources are in `src`. The native declaration is `plugins/elder-souls-death/scripts/Source/ESDeathNative.psc`. The installer keeps the DLL, core plugin, owned scripts, vanilla guards and movies in `Elder Souls - Death`. Each integration installs into `Elder Souls - Death - <pack-id>` with its realm JSON, patched PEX, allowed PSC, and any record or voice files. The installer enables these folders above the core in profiles that enable the core and match their manifest entries. The same mod-relative folders are staged under `.scratch/death-fix/mods` for packaging. Do not install an optional record pack without its masters.

The death movie embeds the original transparent art at build time. The core retains the unchanged original DDS as an unused FromArchive source asset, so Wabbajack acquires the pinned Nexus archive during installation. The movie never loads that DDS at runtime.

The core plugin still references the original `DeathScreen.nif` art object and `NorRmSmMid01.nif` warehouse room. The installer exports those two hash-pinned `InlineFile` entries from the original 1.5.3 `.wabbajack` into `.scratch/death-fix/retained` and includes them in its plan and installed-hashes receipt. `RETAINED_MESHES` in `install.py` records their original archive entry IDs and SHA-256 hashes. The plan rejects a list-owned model reference without a matching mesh destination.

The installer ships a PSC only when that source may be redistributed. The list-owned sources ship. A patched third-party source ships when its original mod or the Creation Kit script archive ships that source. A script recreated from its compiled PEX, marked `upstream_export` in the patch pins, ships only its PEX, and the installer retires any installed source for it. `build_script_overrides.py` records the rule as each script's `ship_source` in `.scratch/death-entry/script-overrides.json`. `compile_scripts.py` carries it into `compile.json`, and the installer refuses a row without it.

The installer always installs the canonical list `ElderSoulsDeath.ini`, replacing stale settings. Keep dev variants in separate dev mods rather than editing the release file. The independent gold switches and restart requirement are documented in the [native companion](../../../plugins/elder-souls-death/README.md).

## Owned state

`ElderSouls_DeathScript` owns the ledger, claim, checkpoint and respawn phases. Its forced player alias forwards load and location events, not bleedout. The native player KillImpl hook accepts ordinary deaths before the engine makes the player dead or bleeding out. It dispatches the controller and exposes a pending-death query for its update poll. The controller arms the hook only after initialization or load recovery.

| Phase | Meaning |
|---|---|
| 0 | Idle. Recovery and training are allowed. |
| 1 | Capture the carried amount and death position before an authored wait. |
| 2 | Hold the native death collapse and play YOU DIED. |
| 3 | Hold black while moving the grave and its light and debiting the captured amount. |
| 4 | Revert transformation, heal, move to the hidden cell with the ragdoll intact, and get up. |
| 5 | Arrive at the checkpoint and confirm standing before fading in. |

The controller initializes at the first 5-second poll after a loaded start pack's gates clear. The Live Another Life pack waits until character creation completes, and its vanilla Helgen start also waits until MQ101 completes, because that start finishes chargen at stage 20 before the cart ride. With no start pack loaded, initialization waits until MQ101 completes. The start position becomes the first respawn point when it is safe and its location has no generated dungeon keyword. A jail, dungeon or hostile-camp start initializes without one; the first safe, idle spot outside every realm domain and dungeon-type location that the player reaches becomes it, without a notice. Until then every death is a vanilla death. The dungeon test applies to this first claim only, so a later death in that dungeon respawns at the claimed point. `python tools/recreate/death/start_claims.py --stage <stage>` classifies every LAL and New Beginnings start this way and exits 1 when a start the curator decided on (the bandit, vampire-lair, necromancer, Forsworn, witch and Northwatch Keep starts defer; the Thalmor Embassy agent keeps its start) gets another outcome.

A load event invalidates the prior suspended worker and resumes the saved phase. Only the controller changes the phase. Recovery closes the claim and clears the ledger before awarding gold. A second death replaces the old grave and amount. The controller never creates a reference in a death or recovery operation.

The controller records the control groups it disables. It does not force a camera mode. The native companion owns its temporary paralysis and killmove protection. The independent UI movie draws YOU DIED and an opaque black hold above loading screens, without world-space art or imagespace fades. Black remains until both standing and native arrival checks succeed. A recovery timeout logs its condition and attempts forced arrival under black; it cannot certify a non-standing arrival.

The grave first moves to the captured position, then to the nearest navmesh vertex in that cell. A water or large vertical correction can use the last dry grounded point in the same worldspace or interior. One fixed marker records that point while idle. This is not a fallback to an unrelated sleep checkpoint. Cells without usable navmesh or a same-area dry point need an in-game result; the source does not prove their recovery path.

`realm_policy.json` defines spatial domains, quest-stage windows, locked-door predicates, recovery owners and the WRLD-flag allow-list. The native hook passes essential and protected owners through to the engine. The controller's recovery policy remains a second check before changing the ledger. If that owner is not ready, the controller restores health and releases the collapse in place. A guarded place, missing checkpoint or global fast-travel veto delivers the stored vanilla kill. Transformation quests' fast-travel disable is not a veto. The WRLD `DATA & 0x02` fallback cannot bypass an explicit guard.

The controller saves the previous checkpoint once per entered domain. A nested memory cannot restore an outside bed. Stage changes and reloads do not push duplicate entries or restore a bed before actual exit. Restoration checks the source's current availability, ownership, dungeon keywords, and realm safety. An ordinary later death does not retest rental ownership.

A temporary global fast-travel veto blocks new checkpoint sleep and death recovery. It does not erase a previously saved bed during domain-exit revalidation. The bed itself must still be available, owned, outside a dungeon, and safe.

Non-spatial recovery owners require a running quest and its actual player alias. OCW training owns recovery during its trigger session. Its crime and Ancano branches can withdraw that protection before the session stops. Compatibility patches track that withdrawal and prevent a competing training heal; they no longer preserve an Elder Souls essential flag. A new training session restores OCW ownership.

Coldharbour has a dedicated entry brazier beside `Vigilant.esm:081E4C` in cell `07FB11`. Activation earns the local checkpoint; merely arriving does not. Both its proposed offset and its flame height require in-game checks. The brazier remains disabled, and activation cannot earn it, until all three placement verification flags in `realm_policy.json` are true. With Dev - Classic running, `python tools/recreate/death/checkpoint_placement.py [--save ES228_Coldharbour]` records the evidence for those flags in `.scratch/death-fix/runtime/placement`: the spot's distance to its nearest navmesh point, the cells and line of sight from the arrival, the loaded actors' distances and hostility, and frames of the brazier and flame enabled for the capture only. It saves nothing. Other checkpoint candidates remain disabled.

A lit, verified brazier is selected again on a later visit to its domain. Exiting still restores the previous outside bed; reentry does not require lighting an already burning bonfire again.

A checkpoint requires uninterrupted sleep and the sleep-start ownership of the actual bed. On 1.6.1170, activating a bed opens the Sleep menu without seating the player, so no sit event or furniture reference names the bed. The native companion records the bed the player activated, and `ESDeathNative.LastActivatedBed` hands it to the sleep that menu starts. Reference ownership takes precedence over cell ownership. The native check includes the required faction rank. Dungeon-type location keywords reject checkpoints unless the same location has `LocTypePlayerHouse`. The generator scans the active load order for matching `LocType` keywords, including mod-added ones. Run `checkpoint_coverage.py` against the winning bed inventory to list any legitimate home or inn that this rule excludes.

## Saving

`[Saving] bRestrictSaving` in the native companion's INI (default 1) decides who saves. The controller applies it at initialization and on every load, so a save follows the current setting, not the one it was made under. Restricted saving holds the engine's save bit (`byCharGenFlag` bit 0) through `ESDeathNative.SetSavingBlocked`, which leaves the waiting bit alone. Every other script in the load order that blocks saving also sets the waiting bit, so the controller reads that bit as another script's block. The 2-second poll sets the save bit again whenever another script, such as a carriage exit or a beast form ending, clears it.

`SaveTheGame` is the only path that saves, and its first test is the switch. It runs one save at a time. It requests the save only after the Book, Inventory, Sleep/Wait, Journal and custom menus close, 1 second after waking from sleep, and never while another script blocks saving. It keeps saving open until `ESDeathNative.SaveCount` shows the engine wrote a save, or for 5 seconds. A load during that window abandons the waiting script (`ESDeathNative.LoadGeneration` changed); `RecoverAfterLoad` then finishes from the saved state: an Elder Scroll save consumes the scroll, and a sleep save reopens the training panel on the next poll. Cancel and Escape close that panel without a purchase, and a confirmation from a stale session closes it without charging.

The Elder Scroll is refused, with a notification, in combat, in the air (`bInJumpState`), or while another script blocks saving; the scroll stays and no save is attempted. The refusal is checked when reading starts and again before saving. The scroll is consumed only after a written save; otherwise "The game could not be saved" shows and the scroll stays. An interrupted sleep neither saves nor moves the respawn point. With the switch off, the controller never saves, takes the scroll away, and holds the save bit only during a respawn.

## Records

The Python generator edits the original Death records with the repository's plugin tooling. `GuardRecords` then writes typed safety lists and synchronizes the master list. This preserves form identities while adding only masters the generated references need.

| Local ID | Role |
|---|---|
| `0DC56B` | Main quest. Scroll alias 0, optional grave alias 1, forced player alias 2. |
| Objective 10 | "Recover your lost gold", with a target on alias 1. |
| `0EA4AF` | Matching radius-200 point light without shadows. |
| `0EA4B0` | Persistent, initially disabled grave-light reference in the warehouse. |
| `0EA4A3` | Fixed safe-ground marker. |
| `0EA4A5` | Warned domains. Jail cells and dungeon keywords are native checks, not form lists. |
| `0EA49E` | Kill reward quest. Ignored summon bases are `ignored_targets` in the realm packs, not a form list. |
| `0EA4A8` | Fixed death-position capture marker. |
| `0EA4A9` | One-time guarded-location warning. |
| `0EA4AC` | Fixed initial checkpoint source, separate from the moving respawn marker. |
| `0EA4AD`, `0EA4AE` | Dedicated brazier activator and entry confirmation message. |
| `Elder Souls - Death - VIGILANT.esp:000800`, `000801` | Coldharbour brazier and its initially disabled vanilla flame. The activator stays in the core plugin. |

The grave uses the repaired soul-tinted fire marker and a separate matching point light. The light moves with the grave during protected respawn phase 3; recovery and load reconciliation only enable or disable it without waiting. There is no sky beam. The generator binds the chicken and prey factions. It retires the old CELL whitelist, including its duplicate and WRLD entries, and the old spell-based death handlers.

The engine marks a Say Once line as said when it plays, before its end fragment shows the entry warning. Turn back would then hide that line for good. `dialogue_overrides.json` lists each patched topic info that carries Say Once. `GuardRecords` copies the winning info into a topic override that holds only the listed infos, clears ENAM bit `0x0004`, and appends any listed `GetStageDone` condition on the owning quest so an accepted line still disappears. The overrides are written to `Elder Souls - Death - VIGILANT.esp`, inserted immediately after the Death plugin. The build fails when a patched info is Say Once without an entry, when a winning info no longer has the listed flags, conditions, fragment script or quest, or when a plugin after the Death plugin would win the info. Each build writes the audit of every patched dialogue fragment to `.scratch/death-fix/say-once-audit.md`.

### Fire grave marker

The retained 1.5.3 `DeathMarker.new.nif` has a collision chain stored parent-first. Skyrim crashes while linking its MOPP shape before the compressed child shape exists. Both animation sequences also retain bindings to removed coal and flame shapes.

The plugin generator builds the repaired model from that hash-pinned source. To build it separately:

```text
python tools/recreate/death/build_marker.py --source <original-DeathMarker.new.nif> --variant soul
python tools/recreate/death/test_marker.py --source <original-DeathMarker.new.nif>
```

The output is `.scratch/death-fix/marker/meshes/ElderSoulsDeath/DeathMarkerFire.nif`. The builder orders collision children first and removes the missing-shape bindings and null palette entries. The curator selected `soul`, the default; `ember` and `crimson` remain comparison alternatives. Each variant recolours both animation loops and the effect shaders and retains palette opacity without the inherited blue palette RGB. It fits the inner and outer surface flames independently along their vertical billboard axis and neutralizes their inherited vertex hue without changing opacity. The inner flame and fire emitter start at the stone's top, with a shorter particle lifetime, lower speed and weaker vertical forces. The stone and its collision stay unchanged. The two world-space particle systems become local-space systems.

The builder leaves the original `AttachLight` node unscaled. Its JSON supplies that node's offset, the matching light RGB, a 200-unit radius and a 0.65 fade. The generator binds the repaired model and creates a separate persistent `LIGH` reference with those values. The installer deploys the generated mesh with the plugin and compiled controller. No embedded light or sky-beam records are shipped.


### Statue warning

A jail, dungeon, camp or vanilla Helgen start begins without a respawn point, so the Statue of Mara warns the player. After the start's own line, the statue shows a silent subtitle and says goodbye. Starts locked in a cell (the jails, "I want to escape this cell" and the Thalmor prison) get the `cell` text; Helgen gets the `helgen` text because the controller waits for MQ101 to complete. The other deferred starts get the `here` text. All three texts are `statue_warnings` in `guard_policy.json`.

`build_plugin.py` writes the warnings into two light plugins, `Elder Souls - Statue Warning - LAL.esp` and `Elder Souls - Statue Warning - New Beginnings.esp`, so that `Elder Souls - Death.esp` masters neither start mod and a list can ship Live Another Life without New Beginnings. After `GuardRecords` writes the Death plugin, `start_claims.py` classifies every start with that build's dungeon keywords, reading the death audit's scan cache (`--records`, default `.scratch/death-audit/scan-cache.json`). Each deferred start's statue topic infos become that mod's plan. `GuardRecords statue <plan>` overrides each winning info: it clears Goodbye, sets Invisible Continue and links a new topic in `ARTHLALChargenQuest`. Each topic's single info shows the warning, carries the statue's `GetIsID` condition, and has the Goodbye, Force Subtitle and No LIP File flags. The build fails when a warned info is no longer a goodbye line without links, when a plugin after the Death plugin overrides one, or when a start has places that both claim and defer.

The build ships a silent FUZ per warning because an unvoiced line passes almost at once in Skyrim. Its duration is `(words / 2 + 1)` seconds, up to 10, matching the list's Fuz Ro D'oh rule. `verify.py` checks byte-identical regeneration, each light plugin's masters, each FUZ's decoded length, and the fix-ledger INFO lists. `install.py` ships the plugins and voice files in their matching `lal` and `new-beginnings` folders; the upgrade manifest enables those folders above the core.

## Training protocol

The private `eldersouls_training.swf` patches the installed Dear Diary training movie. Its non-script tags remain byte-identical. It loads the winning Dear Diary training paper and uses `$EverywhereFont`. It does not override another menu or require UIExtensions.

Papyrus sends the session ID, the ordered 18 base ranks, the weighted sum, and carried gold through `ES_InitSession`, `ES_SetRanks`, `ES_SetSum`, and `ES_SetGold`. `ES_SetRanks` accepts the 18 positional arguments emitted by `UI.InvokeIntA`.

The panel stores 18 pending increments. Current ranks are immutable. Left and right, the mouse decrement and increment controls, and gamepad directions change pending ranks. Decrement cannot go below the current rank. Increment cannot exceed rank 100 or available gold. Confirm sends 18 target ranks and the preview total as a comma-separated payload, with the session ID as the numeric mod-event argument. Cancel sends no purchase.

Each pending rank increases the next weighted sum by one. The preview rounds each arithmetic step to Papyrus's float32 precision, then truncates the final price to an integer. Papyrus recomputes the price from live base ranks for every purchase. It increments one rank, checks the resulting base rank, and charges only if it increased. A changed or failed purchase stops the batch and reports the applied amount. No balance coefficient changes.

## Attribution observations

The Story Manager qualification remains unchanged until the curator decides which non-player kills should pay. The received event logs its victim, killer, level, and award. For a controlled attribution run, call `SetAttributionTracing(true)` on the main quest through DevBench's Papyrus tool. This enables an independent Papyrus Extender kill-event trace without changing rewards. Disable it with `SetAttributionTracing(false)` after the test.

The in-game evidence and per-row outcomes belong in `.scratch/death-fix/report.md`. Compile the Wabbajack list only after the game tests, with MO2 closed.

## Automatic-door coverage audit

Audit an automatic-door inventory against the selected release profile's winning installed records and realm packs:

```text
python tools/recreate/death/audit_automatic_doors.py <automatic-doors.json> --out <report.json>
```

The command prints a door table and retains plugin and pack hashes, linked destinations, domain matches, and cache eligibility in JSON. A guarded destination can require a warning under its quest policy. Cache eligibility means `TrackAutomaticDoor` admits the attached door; it does not prove runtime reachability, attachment timing, or a warning at every quest stage.

## Runtime evidence

Run one row only after the assigned instance is released.

```text
python tools/recreate/death/runtime_tests.py standing
python tools/recreate/death/runtime_tests.py guarded-door
python tools/recreate/death/runtime_tests.py kill-melee
python tools/recreate/death/runtime_tests.py entry-shaders --entry E0001
```

Each row selects its exact save and engine actions from `.scratch/death-fix/runtime/fixtures.json`. `make_fixtures.py` writes that file from real disposable Dev - Classic saves. The definitions in `fixtures.json` beside the runner hold each fixture's steps and checks and, under `rows`, each row's `actions` and expected outcome fields. When a fixture verifies, the generator copies each of its rows' definitions into the row file and resolves `"$name"` to the value the fixture recorded, `"Plugin.esp:LOCAL"` to the load-order FormID, and `${...}` inside console text to the bare hex FormID. `make_fixtures.py --rows-only` refreshes row definitions for already verified fixtures without loading a save. Without fixture names, `make_fixtures.py` skips a fixture that is current: it verified, its save is unchanged since, and its definition, its source save and the installed Death files and profile order (`modlist.txt`, `plugins.txt`, `loadorder.txt`) match the fingerprint it was built with. A named fixture always rebuilds. A fixture step can also be any DevBench call (`{"tool": {"tool": ..., "args": ...}}`), and `save_during_respawn` allows a save while protection is active. An action is a DevBench `tool` plus its exact `args`; a `capture` action records a UI-inclusive screenshot inside the current evidence bundle. The runner rejects controller callbacks as substitute stimuli. Attribution rows also reject synthetic Kill and DamageAV stimuli. `runtime_tests.py --check [items]` lists, offline, every action group and field a row would read but its fixture lacks. `make_fixtures.py --check` lists the same for the definitions alone, as if every fixture had verified, so a missing row definition shows before any game time is spent.

An action can wait for a read-only response before the next input. For example, `{"wait":{"tool":"menu","args":{"action":"describe"},"path":"messageBoxOpen","equals":true}}` waits for the actual confirmation box. `contains` can test a menu name in `openMenus`. Every observation is logged; a timeout fails the row.

The runner verifies the answering executable before changing game state. It quits to the main menu, waits for that menu, holds there for two seconds, then loads the named save. It waits for the loading menu to close, the player to exist, initialization to finish, and the saved respawn phase to settle.

Bed and training rows require observed engine sleep callbacks. Read-only sleep counters prevent an unchanged checkpoint or a closed menu from passing a row that never slept.

| Row family | Additional fixture data |
|---|---|
| Death, grave, recovery | `actions.stimulus` triggers an engine death. `second-death` also uses `actions.between-deaths` and `second_gold`. |
| Transformed death | `transformed_race`, `normal_race`, `normal_controls`, and `preserved_powers` record actual identities and the normal-form control baseline. |
| Bed and restoration | `expected_checkpoint` has `kind` and `domain`; accepted or restored checkpoints also have `expected_source`. Accepted-bed rows use a different source from the starting checkpoint. |
| Guarded or Apocrypha death | The stimulus performs the death in the prepared domain. Apocrypha also records `entry_domain`. |
| Non-spatial quest recovery | `owner-<policy-key>` rows resolve the quest and alias from `recovery_owners`. `actions.owner-outcome` contains only read-only waits or captures of the actual recovery. The college row also requires `owner_destination`, the healing marker's `plugin:local-FormID`, and proves movement to it. |
| OCW boundary | `college-after-training` uses `enter-training` and `leave-training` actions before an ordinary death, without reloading between them. `college-withdrawn` uses a nonlethal real hit in `withdraw-training` to trigger crime or Ancano withdrawal, then tests a normal death. |
| Pre-entry warning | `cancel-entry` and `confirm-entry` actions activate the real entry. `source_cell` and `destination_cell` are the actual VM return values. |
| Training | `actions.sleep` opens the panel through actual sleep. The runner captures the open panel, then runs the purchase or cancellation in `actions.stimulus`. `expected_ranks` and `expected_charge` state the result. |
| Native protection reload | `protected_save` is an actual save made while protection is active. |
| Killmove setting | `killmove-setting` loads an idle save made after the VioLens MCM turned killmoves off. `expected_killmove` is the value the save must keep (0); the runner watches it for `killmove_observation_seconds` (default 3). |
| Attribution | `victims` contains real reference FormIDs; `expected_award` states the unchanged award rule's expectation. The runner observes the final amount for three more seconds to catch duplicate payments. |
| INI off | Restart with all three gold switches off. The row checks their native getters and uses `stimulus`, `kill`, `sleep`, and `guard` action groups. `victims` must begin alive and actually die; the award must remain zero for the observation window. Restore the defaults with a coordinated restart afterward. |
| Saving | `save-*` rows count the numbered, quick, auto and other save files their actions write (`expect.numbered`, `quick`, `auto`, `other`) and check `blocked`, `waiting_blocked`, `scroll` and `checkpoint_kind`. `actions.attempts` holds saves the game may refuse; each outcome goes to `attempts.json`. `actions.death` runs a real death and requires the save bit throughout the respawn. `reload` loads the newest numbered save the row wrote, or `reload.save`, checks the same fields, and with `dismiss` (`cancel` or `escape`) requires the reopened training panel to close without changing gold or ranks. `restricted` is the expected `bRestrictSaving` (default true): `save-off` needs a restart with it off and writes `ES228_SaveOffProbe`, which `save-switch-flip` loads after a restart with it on. `save-window` stays manual unless it ran at or below `max_fps`. `save-scroll-foreign-block` and `save-block-lifted` make the same `Game.SetInChargen` calls a carriage ride makes when it starts and ends. |
| Entry shader review | `entry-shaders` selects a real capture ID from `plugins/elder-souls-death/entry-review.json`, resolves its references, and frames the actual entry. A fixture with a `captures` list is that capture's base save, which opens its quest window; every other capture uses the row's `save`. The runner waits up to 5 s for the native `Entry fog:` line, then captures the default and all four native candidates, and restores the default and camera. Disabled or currently unguarded entries remain manual and cannot approve a shader. `shader_review.py` writes the per-entrance index. |
| Lookup timing | `lookup-timing` lists `places` (`save`, expected `domain`). In each, it times five DevBench calls each of `Utility.GetCurrentRealTime`, `DomainAt` and `GuardDomainAt`, writes `timing.json`, and requires each lookup's median within 5 ms of the round-trip median and its slowest call within 100 ms of it. |
| Statue warning | `statue-*` rows load `ES228_LAL_Statue`, before character creation, so they skip the controller-initialization wait. Each activates the Statue of Mara, selects its `topics` by prompt with real key presses, and samples the dialogue menu's subtitle until the dialogue closes (`subtitles.json`). It requires `description`, then the `warning` text (`cell`, `here` or `helgen`, from `guard_policy.json`) for at least 5 s, or no warning when `warning` is null. It then sleeps in the cell bed, answers the fixture message rules, and checks the start's `cell` or `dungeon` and `checkpoint_kind`. `statue-helgen` instead requires `pending_initialization_quest` (MQ101) to run without completing and the controller to remain uninitialized across several polls. |

Each attempt writes a separate timestamped directory, `.scratch/death-fix/runtime/rows/<row>/<time>`, with `runtime.jsonl`, snapshots, screenshots, the new log text, and `result.json`. State assertions do not certify appearance. Presentation and entry rows remain `manual` after their automated checks until their retained frames have been reviewed.

The default port is 8921. `--native` explicitly chooses the lower-fidelity vanilla screenshot fallback. It cannot produce the provider burst used by the presentation rows. `runtime_evidence.py snapshot <label>` records the same read-only state as a failure bundle; `capture` and `call` record single calls. The controller's `GetCheckpointSource`, `GetCheckpointKind`, `GetCheckpointDomain`, and `GetDomainDepth` queries expose saved state without changing it.

### Verdicts

`result.json` records one verdict in `status`. The command exits 0 only for `pass`, `manual` and `not-applicable`.

| Verdict | Meaning |
|---|---|
| `pass` | Every assertion passed. |
| `manual` | The assertions passed; the retained frames still need review. |
| `not-applicable` | The release list cannot produce the row's state, so the runner records the reason and never contacts the game. `werebear` is the only such row: no enabled mod in `1. Elder Souls` gives the player a werebear form. |
| `fail` | A missing fixture, VM error, or failed assertion. |
| `timeout` | A bounded wait expired while the game still answered, such as a fader stall. |
| `hang` | The game process exists, but DevBench could not run a main-thread task for 60 seconds. |
| `crash` | The game process exited. |

A wait with no new log lines for 30 seconds is a stall. The runner records it in `stalls`, probes DevBench with a main-thread `inspect` read, and keeps waiting to the wait's own deadline while the probe answers. Any failed DevBench call runs the same probe. A probe that cannot run a main-thread task for 60 seconds ends the row as `hang`; a missing game process ends it as `crash`. After a hang or crash the runner skips teardown, because the game cannot answer it.

The runner reads the Papyrus log, `Logs/Script/Papyrus.0.log`, and the native log, `SKSE/ElderSoulsDeath.log`, from the running session's log folder (`game_logs` in `tools/reconstruct/paths.py`): `<profile>\logs` for a `Dev - *` profile once `tools\dev\dev_profiles.py` has installed the MO2 log plugin, otherwise the game's folder under the Documents folder that Windows reports. Each row opens a cursor at their current ends and restarts a cursor when its file shrinks. `result.json` `logs` holds the new Papyrus error and warning lines with their stack lines, every Papyrus line naming ElderSouls, and every new native log line.

### Failure bundles

Every row that loaded its fixture and ended with a verdict other than `pass` or `manual` writes a bundle before teardown releases input. It goes to `.scratch/death-fix/runtime/failures/<row>-<time>`; an entry capture uses `entry-shaders-<capture>-<time>`. `<time>` matches the row's directory under `rows`.

| File | Contents |
|---|---|
| `bundle.json` | Verdict, error, traceback, failed assertion, last passed assertion, last successful DevBench call, stalls, the hang or crash probe with DevBench's `/api/health` answer, the row directory, the read-only state, and the log excerpts. |
| Screenshot | A UI-inclusive capture of the failed state, named by `bundle.json` `screenshot`. |
| `state.json` | Open menus and message box, scene (cell, worldspace, position), player (race, health), base essential flag, bleedout, swimming, death and killmove state, all control groups, the death quest's stage, the controller's getters, `sqv` script variables, carried gold, ledger, `KillMove`, and the native companion's getters. A failed read is recorded under `errors`; reads past two minutes are listed under `skipped`. |
| `runtime.jsonl` | The raw DevBench responses behind the screenshot and `state.json`. |
| `logs/` | The row's complete new Papyrus and native log text. |
| `crash/` | Crash Logger reports (`crash-*.log` in the game's `SKSE` log folder) written since the row started. |

A hang or crash bundle, or one from a row that never verified the game's executable, has no screenshot, `state.json`, or `runtime.jsonl`.

### Batch runs

```text
python tools/recreate/death/runtime_tests.py --batch
python tools/recreate/death/runtime_tests.py --batch standing fall entry-shaders:E0001
python tools/recreate/death/runtime_tests.py --batch entry-shaders --from entry-shaders:E0120
```

With no items, `--batch` runs every gameplay row in table order, then every `entry-shaders` capture, grouped by base save. The bare item `entry-shaders` expands to every capture. `--from` starts at a named item. Each gameplay item runs in its own process, as the one-row command does. Captures that share a base save run in one process (`entry-shaders --entry A --entry B ...`), which loads the save once and reloads it only after a capture fails or leaves state behind (an acknowledged arrival warning, combat, or a respawn). The batch continues after any failure. A call that DevBench abandoned before it started, because a load screen held the main thread, is sent again. `--row-timeout` (default 3600 seconds per item) stops a row process that never returns and records `timeout`.

Two consecutive items that fail the same way stop the batch, before the second is rerun. "The same way" is the verdict, the error and the last DevBench call, with numbers and FormIDs masked. A shared fault, such as a harness that never leaves the main menu, would otherwise fail every later item and relaunch the game for each one.

After a `hang` or `crash`, the batch closes the instance with `tools/dev/lane.py launch main --close`, relaunches it with `--profile "Dev - Classic" --exe SKSE --wait menu --timeout 600` (`--profile` changes the profile; `--who` names the agent in the status file), and continues at the main menu. `lane.py` exits within seconds when the game crashes during the relaunch. `--no-relaunch` stops the batch instead. A failed relaunch stops the batch too. The summary then names the `--from` item that resumes it.

Each batch writes `.scratch/death-fix/runtime/batches/<time>/summary.md`, a table of row, verdict, duration in seconds, and bundle path, and `summary.json` with the result paths. Both are rewritten after every item.

## Integrating a new mod

The 1.5.3 release is a reviewed baseline. Safe structural rules classify ordinary routes and already-guarded spaces. The remaining baseline decisions use exact evidence fingerprints, not a mod-name allow-list. The review breakdown and the recovery-owner handoff are in `.scratch/death-audit/baseline.md`. A baseline acceptance records existing static evidence; it does not certify runtime reachability or enable the conservative fallback inventory.

1. Enable the mod in the selected instance's release profile, `1. Elder Souls`, and finish its load order. Do not launch an editor or the game for the audit. From the repository root, run:

   ```text
   python tools/recreate/death/audit_mods.py --stage <stage>
   python tools/recreate/death/audit_mods.py --stage <stage> --cached --json > .scratch/death-audit/result.json
   ```

   `paths.py` selects the instance. Set `ES_MO2` for another instance. `--stage` (required) names the installed Death build stage whose generated binding plans (`generated-source/realm-records.json`, `plugin/guard-records.json`) and compile manifest (`compiled/compile.json`) the audit compares against. The audit reads active winning plugin records and winning loose or archived Papyrus scripts. It writes only `.scratch/death-audit`. Exit 0 means no unclassified items remain. Exit 1 means decisions remain. Exit 2 means an input or scan failed. The first JSON command needs the output directory to exist, so run the text command first. Use `--cached --json` to reclassify without scanning again. The cache rejects changed instance inputs.

2. Read each finding's stable `plugin:local-FormID`, EDID, evidence, and suggested classification. Use `realms.json`, `transitions.json`, `quest-stages.json`, and `scripts/*.pas` for the full branches and bindings. `references.json` retains physical door chains, lock records, enable parents, and arrival transforms. `inventory.json` retains beds, effective ownership, ownership changes, dungeon keywords, and possible death owners. `integration.json` retains Death plugin consumers and effect candidates. A static call site or a missing route is not proof that a player reaches a branch or cannot return.

3. Classify each realm in `realm_policy.json` without changing its schema. Use `Locked` for an established one-way resident domain. Use `Returnable` only with a usable player return path. Use `Conditional` for a spatial domain whose lock depends on a quest event, door state, or progression segment. Record exact start and release events, including alternate completion branches. A numeric stage interval alone does not prove reachability. Include location descendants and locationless side rooms. Put reviewed research and its evidence in `scan/policy.json` and `scan/reviewed_realms.json`. Do not promote the unproved fallback inventory to a confirmed deny.

   Do not use CELL DATA `0x0004` as a lock flag. It means "Can Travel From Here", and ordinary interiors often lack it. WRLD DATA `0x02` means "Can't Fast Travel", but misses Coldharbour, Skuldafn, and other locked realms. A parent-world link is not a travel path. Check the direction of each door transition. A one-way entrance is not a return path. Exclude debug, test, holding, and resource rooms from return paths. Locked, disabled, and enable-parent-controlled doors do not establish ordinary return. A flag allow-list bypasses only the world-flag veto, never an explicit domain guard, active gate, quest-owned recovery, or global fast-travel disable.

4. Choose a local checkpoint only for a stable resident segment. Prefer an earned checkpoint after the one-way entry and before a boss trigger. Use the actual quest arrival marker or the winning XTEL arrival transform as placement evidence. Do not move the player to the door object's origin. Leave checkpoint verification fields false until you have checked the navmesh, entry side, and boss boundary in game. Short memories, flooding arenas, and one-shot scenes usually retain vanilla death. Preserve nested-domain restoration so a memory returns to its outer realm's checkpoint, not a bed in Tamriel.

5. Decide the pre-entry warning and fog shader at the actual player-triggered precursor. Follow `player_triggered_precursors` back through local activation, trigger, dialogue, and quest-fragment callers. Read `inventory.json`'s `entry_precursors` for the hand-reviewed entry inventory and script overrides. Compare their selected PEX hashes before reuse. Local caller chains do not prove cross-script entry coverage. Cancel must leave the player on the source side without advancing the quest. Confirm must run the original transition once. Decide both ordinary door travel and scripted teleports. Use the resolved domain rather than a mod-name exception. Verify the shader on both sides, during cancellation, and after reload.

6. Check quest-owned recovery before adding a checkpoint or forcing vanilla death. Trace the exact player alias and its bleedout handler. Apocrypha's Black Book controller owns its recovery and takes precedence over Elder Souls respawn. An NPC's resurrection or bleedout script is not player recovery. Record the recovery quest, player alias, and spatial scope in the realm policy. Do not kill an essential player or suppress the owning quest's handler.

   For a non-spatial recovery owner, add an optional `recovery_owners` row with the exact quest and player-alias index. The runtime predicate must match the alias's actual protection lifetime, not merely a convenient quest stage. The audit matches that exact pair. A listed `precursors` activator requires its reviewed raw-record hash and either its upstream PEX hash or an exact verified list-owned compiled override. The audit checks the stage's `compiled/compile.json` against the generated override manifest `.scratch/death-entry/script-overrides.json`, the patched source bytes, and the stage's compiled PEX bytes. The selected PEX must have that compiled PEX's code: the Papyrus compiler stamps build times and emits members in no fixed order, so two builds of one source differ in bytes but not in code. The override must also name the reviewed upstream PEX hash. An unknown PEX or stale build provenance reopens the precursor.

7. Review the bed evidence and rental scripts. Bed-reference ownership takes precedence over cell ownership. Check the required faction rank and ownership at sleep start. A rental must grant that actual bed to the player, then remove the grant when the rental ends. Uninterrupted sleep is required. Compare the location's winning keywords against the generated dungeon exclusions. `LocTypePlayerHouse` exempts an otherwise dungeon-tagged home. Run `python tools/recreate/death/checkpoint_coverage.py` after generation to find homes or inns excluded by those keywords.

8. Update the files that own the decision. Use `realm_policy.json` for runtime domains, quest windows, recovery owners, flag exceptions, and checkpoints. Use `guard_policy.json` for permanent guards and `realm_corrections.json` for corrected memory worlds or segment locations. Keep evidence-backed realm research in `scan/reviewed_realms.json`. Its `baseline_reviews` table records the eight world reviews and four player-recovery reviews.

   Saved domain indices, warning tokens, recovery-owner flags, and checkpoint FormIDs come from `domain_slots.json`. They do not follow the order of keys in `realm_policy.json`. Add a domain anywhere in that list. The realm-policy generator appends a slot for it and keeps every existing slot. Do not reorder `domain_slots.json`. Do not put a new key in an empty slot. The generator refuses both.

   `guard_policy.json` cells are reviewed interior jail cells, not name matches. `UnsafeCells` tests the parent cell, which outdoors is a whole 4096-unit grid cell of open world, so `GuardRecords` and the audit reject an exterior cell. Guard an open-world prison yard with a Conditional realm domain instead. A domain with `allow_after_release` counts as released only after one of its windows' end stages is done; a quest that never started leaves its jail cells unsafe.

   Prefer a tested structural rule when the evidence proves the whole pattern. The audit recognizes a cell in an ordinary reviewed world, an ordinary return route without a quest domain or gate, gates within the same guarded domain, and gates with an alternate reviewed return on both sides. It also classifies the death system's own transport: player moves bound to `Elder Souls - Death.esp` records, and a cell that plugin defines when only its records move the player there. The runtime rows test that transport. An EDID containing "debug" or "test" does not prove that content is unreachable.

   To accept one remaining item, copy its complete `review_key` into `audit_decisions.json`. Set `fingerprint` to the finding's exact `fingerprint`. Add `classification`, a concrete `evidence` explanation, `reason_code`, `reviewer`, and an ISO `date`. Do not invent a return route for an unresolved dynamic teleport. Use an explicit static-candidate classification when that is all the evidence supports.

   Baseline reason codes use the prefix `baseline-1.5.3-reviewed-`. Their suffixes distinguish `world-return`, `ordinary`, `gate`, `scripted-entry`, `inferred-cell`, `dynamic-teleport`, and `unbound-teleport`. Use a new version or integration-specific reason code for a new review. These codes describe the review, not a wildcard rule.

   The fingerprint includes the candidate's source record, its evidence, the referenced source record data, and any named review scripts. DynDOLOD.esm, DynDOLOD.esp, and Occlusion.esp do not supply review records. The scanner retains their actual winners for behavior evaluation and records the last non-generated record separately for fingerprints. Regenerating LOD alone does not reopen a review. A changed source record, binding, branch, or selected script reopens its acceptance. For a verified Death entry override, the fingerprint uses the PEX's code hash instead of its file hash, so rebuilding the same patched source keeps the acceptance. Blank or incomplete review metadata does not count. A decision cannot hide a missing required domain, missing policy form, parser error, correction, or stale binding.

   Existing `audit_decisions.json` hashes remain unchanged. `audit_review_migrations.json` maps a legacy key to its source-record fingerprint only after replaying a frozen candidate and reproducing its exact reviewed hash. Each entry names the original or current full capture that proves it. An unverifiable review stays unmigrated and open. `migrate_audit_reviews.py` also requires identical source plugin hashes and relative order between captures. It permits the seven new LOD BSA loaders only after verifying their bytes and confirming that they contain no records beyond TES4. Reproduce the migration and audit reports with:

   ```text
   python tools/recreate/death/migrate_audit_reviews.py --frozen .scratch/esd-synthesis/oracle --source-only .scratch/esd-synthesis/oracle-final --current .scratch/esd-patcher/python --stage .scratch/death-fix --proof .scratch/esd-patcher/source-review-proof
   ```

   Regenerate the compiled policy and plugin bindings:

   ```text
   python tools/recreate/death/compile_scripts.py
   python tools/recreate/death/build_plugin.py
   python tools/recreate/death/audit_mods.py --stage <stage> --cached
   python tools/recreate/death/test_audit_mods.py
   python tools/check_paths.py
   ```

   `compile_scripts.py` runs the realm-policy generator and the script-override builder. `build_plugin.py` regenerates the typed realm and guard bindings, dungeon keywords, and entry integration. If you change the research, rerun the audit without `--cached`. The tests build their own fixture records and never read the audit cache. One removes a required world domain from a fixture policy and requires the audit to report that world.

9. In a coordinated game slot, test entry cancellation and confirmation, warning order, both fog-shader sides, and scripted entry precursors. Test death before and after a checkpoint, each lock and release branch, nested entry and restoration, reload during recovery, and every new quest-owned recovery. Sleep in the owned, unowned, rented, expired-rental, and dungeon-tagged beds. Check the grave, gold ledger, quest progress, and restored checkpoint. Retain the runtime fixture, logs, and frames described above. Static audit success does not certify those game results.

