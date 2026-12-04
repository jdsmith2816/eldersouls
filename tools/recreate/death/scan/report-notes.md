# Locked realms and death-teleport guard

The goal is to prevent a death teleport from stranding the player or breaking a quest. This report inventories every winning non-Tamriel worldspace and every directly detected scripted interior gate or player-teleport destination in the release profile. It also proposes local checkpoint candidates.

## Decision

Use explicit worldspace, location-descendant, and cell domains, qualified by quest events where the same place becomes returnable. Keep the global fast-travel toggle as a conservative veto. Do not use the absence of the interior fast-travel permission bit as a quest-lock detector.

There are two different reasons to bypass the new death system. One is a lost return path. The other is a quest that already owns player recovery, such as the Black Book controller. Bypassing Elder Souls respawn must preserve that quest's handling. It must not forcibly kill an essential player or suppress a scripted recovery.

The inventory is exhaustive for WRLD records and the direct call patterns stated below. It is not a formal proof of every possible Papyrus execution. "Conditional, inferred" is an explicit conservative classification where a direct stage window or an unrestricted return cannot be established. The implementation data keeps those candidates separate from the named deny domains. This distinction matters. A script lock call can control an optional door rather than the only entrance.

## What the flags actually mean

- WRLD DATA bit `0x02` is "Can't Fast Travel". The native form is `TESWorldSpace` data flags, not a parent-world WNAM test.
- CELL DATA bit `0x0004` is **"Can Travel From Here"**. Ordinary interiors normally lack it. Its absence is not a "quest locked" or "no return" flag.
- CELL record-header bit `0x00080000` is "Can't Wait". It is not a fast-travel prohibition or a proof of a one-way realm.
- CELL DATA bits `0x0001`, `0x0080`, and `0x0100` mean interior, show sky, and sky lighting. They do not establish an exit policy.
- A WRLD parent link and a Location parent link describe different relationships. A child world whose parent is Tamriel is not thereby reachable from Tamriel.

Exact flag definitions are in `.scratch/death-review/wbDefinitionsTES5.pas:6460-6484,13003-13013`. The installed CommonLib definition independently names `kCanTravelFromHere` and `kCantWait` in `plugins/extern/CommonLibSSE-NG/include/RE/T/TESObjectCELL.h:134-146,175-185`.

Coldharbour `Vigilant.esm:06D275` has WRLD DATA `0x00`. Skuldafn `Skyrim.esm:0278DD` and Pelagius's mind `Skyrim.esm:034240` have `0x01`. The native world flag misses all three. VIGILANT Wasteland has `0x8A` and TrueEnd has `0x0A`, so the world flag does cover those two. The previous bed inventory's table is not the source of flag values here; this report rescans the winning records.

## Signal coverage

| Signal | What it covers | What it misses | False positives or limits |
|---|---|---|---|
| Native WRLD `DATA & 0x02` | Many small outdoor dungeons, VIGILANT's flagged dream/end worlds, Apocrypha, several Glenmoril missions | Unflagged Coldharbour, Skuldafn, Pelagius's mind, Scuttling Void, Unslaad's worlds, unflagged Beyond Reach pockets; every interior-only realm | Flagged ordinary caves, Vuldur, Grimreach, Dimfrost, and the witch woods have return routes. Use an allow-list only for this flag veto. |
| Native CELL `!(DATA & 0x04)` | Most interiors, including many dangerous ones | Outdoor locks and any travel-permitted cell with a scripted gate | It rejects almost every ordinary house, inn, and dungeon. Do not implement this as a general deny. |
| `!Game.IsFastTravelEnabled()` | Global `Game.EnableFastTravel(false)` sequences, including MQ201 and Unslaad quest 05 stages 80 through 109 | VIGILANT has no winning `Game.EnableFastTravel` call. Glenmoril's direct door blocks do not require a global disable. Beyond Reach often disables individual map markers instead. Torpor memories and other scripted interiors need not toggle it. | It is mutable global state. Other mods can turn it back on. A transport or transformation can also disable it without a one-way realm. The presence of a call does not prove the value at a future death. |
| Explicit Location FormList, including parent traversal | Named realm roots cover many interior/exterior cells, including Coldharbour's nested locations | Exterior cells with no XLCN, detached worlds with different roots, cells with missing or reused locations, same-cell quest-state changes | Check descendants explicitly. Exact current-location membership alone misses children. `Skyrim.esm:018EE6` is used for Azura's Star but is also assigned to the installed Wayshrines Aetherial Rift cell, so Location identity is not always unique to the intended realm. |
| Quest-stage or event window plus spatial domain | Reused places such as Nightcaller Temple, the embassy, Unslaad gates, Glenmoril airship missions, Lull's cross-quest hub lock | Unresolved indirect portals, resettable/replayed quests if modeled as a single numeric interval, a death between a stage update and its teleport | Use `GetStageDone` for alternate completion branches and actual residence for one-shot realms. Never require stage greater than zero for a stage-zero entry. A release can be boss death rather than a numeric stage. |
| Allow-list for flagged returnable worlds | Avoids unnecessary vanilla deaths in ordinary flagged dungeons and returnable add-on worlds | It adds no protection for a locked place | It must never override a specific deny, an active quest gate, a quest-owned recovery, or the global toggle. An allow-list based only on the mod name is unsafe. |

No one signal covers the inventory. A minimal practical combination is explicit domain identity plus active quest-event exceptions, with a conservative global-toggle veto. The world flag is useful as an additional fallback, not a complete detector. Keep the generated unproved candidates as a distinct conservative fallback policy rather than claiming their flags prove a trap.

## VIGILANT already changing death

The winning scripts do not show a general VIGILANT player resurrection, `StartDeferredKill`, `EndDeferredKill`, or `Game.EnableFastTravel` hook. Its Safety quest `Vigilant.esm:485E06` binds the player alias with flags `0x0090`, not Essential `0x0040`. Its MCM and other direct player aliases likewise do not prove player immortality.

Do not confuse NPC recovery with player recovery. `BMLamaeImmortalCurseScript` is bound to `zzzBMMq03` alias 4, `LamaeZombie`. Its `OnDying` resurrects that alias actor and starts combat against the player. The quest's stage 90 `Resurrect` also targets `LamaeZombie`. `AoMSetStageOnBleedout` is bound to the Daughter/other NPC aliases, not the player. `CHAliasOrderChampionEscapeScript` is bound to the Order Champion alias. Their names and death events are not evidence that a player can safely die in Coldharbour.

Apocrypha is different. `Dragonborn.esm:016E21 DLC2BookDungeonController` has an Essential player alias. The winning USSEP `DLC2BookDungeonPlayerAliasScript.OnEnterBleedout` invokes the controller's `PlayerInBleedout`. That function checks the Apocrypha location/world and invokes `MovePlayerHome(true)`. Preserve that owner rather than adding a foreign local respawn or forcing a reload over it. The full bytecode and VMAD binding are retained in `script-evidence.json` and `scripts/`.

This is static evidence, not a claim that the game was run. In particular, alias ownership, spell application, and the ordering of concurrent scripts at a lethal hit remain runtime behavior.

## Why an ordinary door graph is not enough

The first physical graph connects Coldharbour to Tamriel through VIGILANT's debug room. The relevant chain includes `Vigilant.esm:36522E` in `zzzAoMDebugRoom`. That door has an XLOC lock record. It is not a legitimate repeatable player return. Glenmoril has a similar debug-room connection. The usable-route inventory excludes debug/test/holding/resource cells, initially disabled/deleted doors, doors with enable parents, and doors with lock records. A missing route after that filter is not proof that a scripted portal does not exist. The script index supplies those separate mechanisms.

Darkend has an ordinary ship door chain and an installed wayshrine. Beyond Reach and Wyrmstooth also have installed wayshrine compatibility plugins. There is no corresponding active VIGILANT wayshrine compatibility plugin in the scanned profile. Do not infer that WayshrinesIFT can rescue Coldharbour because it rescues Darkend or the Reach.

## Local checkpoint policy

Prefer an **earned** checkpoint for a long, stable locked realm. Keep true death until the player reaches it. Coldharbour's Mathmalatu Priory entry marker `Vigilant.esm:081E4C` is the strongest entry candidate in this audit. The quest already teleports the player there, and it is before the main realm's progression. The marker remains a candidate, not a verified navmesh-safe checkpoint.

Automatic activation is an alternative only after both the lock event and actual arrival in the intended domain. A quest fragment can execute the stage before completing its move. Setting the checkpoint from that stage alone can select an entrance on the wrong side of the transition. Automatic activation also changes the difficulty of the first traversal. Earned activation requires a new dedicated brazier or rest interaction beside the arrival marker; it must not activate the quest's XMarker or door itself.

| Realm type | Automatic option | Earned option | Recommendation |
|---|---|---|---|
| Long stable one-way realm, such as Coldharbour or Scuttling Void | Select the entry candidate after arrival; preserve the previous bed once | True death until the entry brazier is reached | Earned by default. Automatic is a curator choice after entry-side safety is verified. |
| Mission realm with an airship, chapter gate, or replay quest | A stage-specific checkpoint can become invalid when the mission advances | A checkpoint must be tied to the current mission segment, not the whole mod | Earned per stable segment. Invalidate on the next gate transition. |
| Short memory, Azura's Star, Pelagius scene, Lamae dream, Dagon arena, flooding sanctuary | Can replay triggers or revive into an already-ended encounter | Can leave a checkpoint in a scene the quest will never recreate | Keep vanilla/quest-owned death. Existing arrival markers are listed for placement evaluation, not approved for reuse. |
| Apocrypha | Conflicts with the Black Book controller's recovery | Conflicts with the same owner | Keep the quest's own recovery. No Elder Souls local checkpoint. |
| Returnable hub with a temporary story lock, such as Lull-Mor or Unslaad | Can place the checkpoint behind a later locked door | Safe only while its segment remains reachable | Earned only if its local segment is stable. Clear or replace it when the release/next-lock event occurs. |

Every locked or conditional world and every generated locked/conditional interior has a `checkpoint` object in `realms.json`. It contains an exact existing marker or a winning XTEL arrival transform when one exists. A missing placement is explicit. It means no defensible static placement was established, so the recommendation stays true death. The JSON includes separate automatic and earned activation rules and their risks.

Before any candidate is installed, the implementer must establish that it is on navigable ground, after the one-way entry, before a boss trigger, and in the same reachable segment as the player's current progression. These facts cannot be established from a marker's name or position alone. No game was launched, as required.

### Reset and restoration rules

- A respawn must not reset a quest, resurrect a quest boss, clear an alias, unlock a door, replay an entry scene, or re-run the quest's arrival fragment. Moving the player alone does not establish that an encounter can be repeated.
- Keep a domain stack. A VIGILANT memory entered from Coldharbour must restore the Coldharbour checkpoint, not a bed in Tamriel.
- Save the previous bed once on domain entry, not on every stage notification or reload. Otherwise a local checkpoint can overwrite the bed it is meant to restore.
- On a gate or stage change, check that the local point remains in the player's reachable segment. An entry checkpoint behind a newly disabled door is invalid even if its FormID still exists.
- Restore the old bed only after actual exit. A terminal quest stage can run while the player is still in the realm.
- Revalidate the restored bed. Ownership, enable parents, deleted references, and quest locks can change while the player is away. An invalid old bed must not cause an automatic external teleport.

## Evidence and rerun

Run `python tools/recreate/death/audit_mods.py` from the repository root. It reads the selected instance's release profile and writes only `.scratch/death-audit`. It never launches Skyrim, MO2, xEdit, or Creation Kit.

- `scan-cache.json` holds winning WRLD, CELL, LCTN, QUST, keyword, VMAD, and physical door data. It reuses the prior bed inventory's parser, not its cached conclusions.
- `references.json` adds every winning placed reference, its cell/world, teleport target, lock and enable-parent data, linked references, and checkpoint-marker transforms.
- `extra-attachments.json` includes VMAD attachments on types outside the bed inventory, including magic effects and activators.
- `script-evidence.json` and `scripts/*.pas` retain winning PEX providers, content hashes, full retained function instructions, property bindings, and disassembly. Loose files override archives. Active plugin-associated archives are processed in load order.
- `transitions.json` retains direct native calls with bound properties and inherited quest properties resolved where possible. It does not execute branches. Calls from unbound scripts are not asserted to run.
- `quest-stages.json` retains stage indexes and raw quest conditions.
- `policy.json` holds the curated domain conclusions. `report.py` combines those with the full inventory into this report and `realms.json`.

The scanner reads all winning scripts for travel, control, activation, lock, stage, and death-recovery calls. Dynamic aliases, property writes at runtime, arrays of destinations, generic callbacks, and script timing can remain unresolved. The JSON records direct evidence and inferred policies separately. It does not label a missing route as a proved absence of every possible route.

