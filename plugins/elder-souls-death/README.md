# Elder Souls - Death

Elder Souls - Death replaces ordinary death with a return to your last safe checkpoint. Gold replaces Souls for recovery and skill training.

[Read the HTML guide](docs/index.html) in a browser, or download it for offline reading. This README is the text reference.

## Kill rewards

Direct kills and player-attributed damage-over-time kills award gold. Kills by your summons and reanimated thralls also award gold, because Skyrim credits a commanded actor's kill to you. A follower's own kill awards nothing, as in 1.5.3: Skyrim names the follower as the killer, and the reward requires the player.

If Skyrim reports no killer, you receive the normal reward only when the victim took player-owned damage within the last 15 seconds of unpaused play. Player-owned damage includes damage from your current followers and commanded actors. A known non-player killer never receives this extra credit. Damage records are cleared when the victim dies or unloads, and when you load a game.

This rule covers bleeds such as Rip and Tear. An effect that kills more than 15 seconds after the last player-owned damage does not qualify through the no-killer rule. Gold amounts and excluded targets are unchanged.

## When you die

1. Your character collapses and the **YOU DIED** title appears over the scene.
2. The screen turns black while the mod places your grave, restores health, and returns you to your checkpoint.
3. The world returns only after your character is standing and the camera is ready. Saving, the pause menu, the Journal, and the Tween menu stay blocked during recovery. The console remains available.

Recovery timers and ragdoll stability count only simulated play, not time spent in the console or paused menus. If the controller does not acknowledge a death within 10 seconds of simulated play, the native safety watchdog restores ordinary death and reload.

Recovery removes temporary active effects marked hostile or detrimental, restores health and stamina, and cures disease. Blessings, Standing Stones, worn enchantments, and permanent abilities remain.

The grave holds the gold you carried at death. Follow its compass or map marker and the **Recover your lost gold** objective. Activate the grave to recover the gold once. A second ordinary death moves the same grave and replaces its recoverable gold. The old amount is lost.

The tombstone has a pale, soul-tinted fire and a matching 200-unit point light. There is no sky beam. The grave uses nearby navmesh. If water or a large height correction makes that position unsuitable, the mod can use your last dry, grounded position in the same area. A notification identifies that fallback.

An uninterrupted sleep in an owned bed that Skyrim lets you use without a crime sets your checkpoint. This includes rented beds, qualifying faction beds, and an NPC's bed when your relationship permits its use. Unowned beds do not qualify. Dungeon beds do not qualify unless the location is also a player home. Rental expiry never invalidates a bed checkpoint earned from legitimate sleep, including after you return from a guarded place.

You can take your time choosing how long to sleep, including with unpaused menus. Closing the bed's menu without sleeping does not earn a checkpoint or credit a later wait.

The authored sleep-checkpoint places are exceptions. In those cells, any bed sets your checkpoint, even after interrupted sleep, without an ownership or dungeon test. These include the original supported places in Darkend, The Tale of Tsatampra Xiros, and Waking Nightmare. Outside an active guarded realm, their checkpoints also ignore fast-travel vetoes.

Darkend's inherited worldspace entry now matches your worldspace instead of your parent cell. This fixes the original entry's failure to recognize exterior beds. The other authored entries still match individual cells.

In Coldharbour, use **Light bonfire** beside your arrival to earn the local checkpoint. Death before lighting it reloads a save. Death afterward returns you to that bonfire. Leaving restores your previous outside checkpoint, and returning selects the lit bonfire again.

A new character receives a checkpoint after reaching safety. The vanilla Helgen start waits until you escape Helgen. Until a checkpoint exists, death reloads a save. See [Supported mods](#supported-mods) for alternate-start rules.

Werewolf and vampire lord deaths use their owning transformation scripts to return you to normal form under black. A death during the wind-up, before the change of form, cancels the transformation. Learned powers and perks remain. A reversion failure does not deliberately kill you. Recovery attempts arrival in the current form instead.

## Guarded realms and entry warnings

Some places cannot safely return you to an outside bed. In a guarded place, death uses Skyrim's ordinary death and reload without replacing your previous grave. A quest's temporary fast-travel block can also prevent respawn. The transformation quests' own fast-travel block is excluded.

### Which places are guarded

The policy checks individual worlds, cells, locations, quest stages, and locked exits. A guarded realm can be a small interior or a temporary quest interval, not an entire map.

The installed core pack covers these places in Skyrim and its official DLC:

| Content | Guarded places or intervals |
|---|---|
| Skyrim | Azura's Star, Pelagius's mind, Nightcaller Temple, Skuldafn, Sovngarde and the Hall of Valor, Japhet's Folly, the Thalmor Embassy, Irkngthand, and Cidhna Mine. Some guards apply only during quest intervals. |
| Dawnguard | The Soul Cairn and its guarded interiors. |
| Dragonborn | Apocrypha warns on Black Book entry, but the Black Book quest keeps its own death recovery. |
| Other guards | Jail locations and supported prison cells, plus worlds with the no-fast-travel flag unless explicitly allowed. |

Brawls and the Companions rampage retain their own recovery where applicable. Sovngarde has no local respawn.

The realm policy and guard policy define the exact conditions. Mod-specific realms and exceptions appear under [Supported mods](#supported-mods).

### Enter or Turn back

Before an unwarned guarded door or supported portal takes you through, the mod asks:

> Death here is final. No fire will call you back.

Coldharbour instead explains its earned checkpoint:

> Light the bonfire at your arrival to earn a respawn point. Until then, death here is final.

Choose **Enter** to continue the original interaction once. Choose **Turn back** to stay outside. Cancellation preserves the quest stage, inventory, equipment, linked references, and one-shot trigger state. The Nightcaller potion is refunded if you turn back. Patched dialogue remains available for another attempt.

Automatic doors show the same choice before travel. After **Turn back**, walk out of the door's activation range and approach again. Standing on its threshold does not repeat the prompt.

Scripted trips warn at the player decision that starts the trip. These include dialogue, Black Book reads, potions, transport menus, and supported walk-in triggers. Cancelling leaves the quest and travel state unchanged.

Warnings are remembered per domain after you actually arrive, not merely after you press **Enter**. A locked door or cancelled continuation does not consume the warning. Nested domains retain separate confirmations. Returning within an already warned domain does not repeat its warning. Outside a defined domain, an arrival notice is remembered for the location, or for the worldspace if the exterior has no location. An interior without a location uses its cell.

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
| [Beyond Reach](docs/mods/arnima.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/3008) | 3 named realms. Prison cells that block ordinary respawn; Authored any-bed sleep checkpoint cells. |
| [Darkend](docs/mods/darkend.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/10423) | No named realms. Authored any-bed sleep checkpoint cells; Authored any-bed sleep checkpoint worlds. |
| [Faction - Pit Fighter and Travels](docs/mods/pit-fighter.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/22513) | 1 named realm. |
| [Forgotten Dungeons](docs/mods/forgotten-dungeonssse.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/449) | No named realms. Worlds exempt from the no-fast-travel-flag guard. |
| [Forgotten Magic Redone](docs/mods/forgottenmagic-redone.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/12711) | No named realms. Actors or bases excluded from kill-gold rewards. |
| [G.R.I.M](docs/mods/grimmerreaper.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/41816) | 1 named realm. |
| [GLENMORIL](docs/mods/glenmoril.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/32998) | 3 named realms. |
| [Hammet's Dungeon Packs](docs/mods/hammetdungeons.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/12186) | No named realms. Prison cells that block ordinary respawn; Worlds exempt from the no-fast-travel-flag guard. |
| [King of Worms, Queen of Dawn](docs/mods/king-of-worms.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/35779) | No named realms. Authored any-bed sleep checkpoint cells. |
| [Krovaxis](docs/mods/krovaxis.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/34750) | No named realms. Authored any-bed sleep checkpoint cells. |
| [Land of Vominheim](docs/mods/vominheim.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/31472) | No named realms. Worlds exempt from the no-fast-travel-flag guard. |
| [Lucien](docs/mods/lucien.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/20035) | 1 named realm. Prison cells that block ordinary respawn. |
| [Obscure's College of Winterhold](docs/mods/college.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/20514) | No named realms. Quest recovery owners. |
| [Providence and Pestilence](docs/mods/providence-and-pestilence.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/35237) | No named realms. Authored any-bed sleep checkpoint cells. |
| [Relics of Hyrule](docs/mods/relicsofhyruledragonborn.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/12244) | 1 named realm. |
| [Skyrim Underground](docs/mods/akskyrimunderground.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/131) | No named realms. Prison cells that block ordinary respawn. |
| [Teldryn Serious](docs/mods/tsr-teldrynserious.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/5541) | 1 named realm. |
| [The Tale of Tsatampra Xiros](docs/mods/tsatampra-xiros.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/36707) | No named realms. Authored any-bed sleep checkpoint cells. |
| [The Tools of Kagrenac](docs/mods/tools-of-kagrenac.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/14168) | 2 named realms. |
| [The Wheels of Lull](docs/mods/wheelsoflull.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/748) | 2 named realms. Prison cells that block ordinary respawn. |
| [UNSLAAD](docs/mods/unslaad.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/11789) | 1 named realm. |
| [VIGILANT](docs/mods/vigilant.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/11849) | 24 named realms. Prison cells that block ordinary respawn; Worlds exempt from the no-fast-travel-flag guard. |
| [Waking Nightmare](docs/mods/waking-nightmare.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/34329) | No named realms. Authored any-bed sleep checkpoint cells. |
| [Wyrmstooth](docs/mods/wyrmstooth.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/45565) | No named realms. Prison cells that block ordinary respawn; Worlds exempt from the no-fast-travel-flag guard. |
| [Zulfardin, the Wretched Hive](docs/mods/zulfardin.md) · [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/33889) | No named realms. Authored any-bed sleep checkpoint cells. |
<!-- END GENERATED SUPPORTED MODS -->

## Training and saving

After uninterrupted sleep, the training panel lists all 18 skills. Add or remove pending ranks, review the gold total, then choose **Confirm** or **Cancel**. Each rank increases the next price. Early ranks are free until your skills total about 160. Only ranks actually gained cost gold. Cancel and Escape spend nothing.

With the default save restriction, sleep saves after updating the checkpoint. Outside authored sleep-checkpoint places, interrupted sleep does neither. The Elder Scroll (Break) saves where you stand and is consumed only after a successful save. Combat, jumping or falling, and another script's save block prevent its use and leave the scroll intact. A failed save also leaves the scroll intact and shows a notice.

A missing scroll returns about every 15 minutes of play and after uninterrupted sleep. The mod also saves at character initialization, at the first safe checkpoint after a deferred start, and at a successfully lit checkpoint brazier. These are numbered saves, not quicksaves. Loading a sleep save reopens training, which you can dismiss without buying anything.

## Settings

Edit `Data/SKSE/Plugins/ElderSoulsDeath.ini` in the winning mod, then restart Skyrim. The tracked defaults are in ElderSoulsDeath.ini. The installer replaces stale settings with that file.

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

The boolean switches default to `1` when absent. Shader values accept an effect shader's `plugin:local-ID` or `0`. The shipped shader values are all `0`.

Turning all three gold switches off leaves respawn, YOU DIED, the grave's fire and light, its objective, and guarded-realm handling active. Saving is independent. While training is enabled, the mod suppresses use gains for its trained skills and disables ordinary trainer purchases. Turning training off restores the active load order's rules rather than invented replacement values.

## Requirements and compatibility

Elder Souls - Death requires Skyrim runtime **1.6.1170** and **SKSE 2.2.8**, with matching SKSE scripts and Address Library data. The plugin rejects runtimes older than 1.6.1170. Later runtimes are not tested. Skyrim 1.5.x and VR are not supported.

Install the complete Death mod, not the DLL alone. It needs SKSE and Papyrus Extender scripts. The training movie needs Dear Diary resources. Optional record packs need their masters. Packs with missing requirements are skipped.

Essential and protected recovery owners keep the engine's recovery path. Transformations from other mods must keep the corresponding vanilla transformation quest and recorded normal-race contract. The plugin does not assume a default race.

Death protection temporarily suppresses the global KillMove selector, which also prevents ordinary NPC-on-NPC killmoves during recovery. It restores the prior value afterward. An idle save retains its own VioLens setting. Unsupported native death records from unreleased builds are discarded, not migrated.

Each hook validates its own address and instruction boundary. A rejected hook disables its feature and logs the failure. Core hook failures produce an **Elder Souls - Death:** safety message after the HUD opens. If death interception is unavailable, deaths use Skyrim's normal reload. The automatic-door hook has separate validation and logging; its failure does not remove picked-door interception.

## Warning limits

Warnings have the following timing and installation limits.

| What you might see | What to do or expect | When it can happen |
|---|---|---|
| No arrival reminder after a realm entry. | You already chose **Enter**. The realm's death rules still apply; only the reminder is missing. | Saving or loading in the same instant you confirm an entry. |
| An old warning box reappears after a load. | Answer it as usual. Travel only happens through the door or portal you actually use. | Loading a save made while a warning was open, then opening another warning straight away. |
| An automatic door shows the after-arrival **Continue** notice instead of **Enter** or **Turn back**. | The realm's death rules apply. The notice cannot undo travel. | Walking through the door while the area around it is still loading. |
| Two warning boxes at once. | Answer both. Each applies to its own entry. | A quest's realm warning and a door warning in the same instant. |
| A late warning for a door you already left, and accepting it does nothing. | The old travel is discarded, so nothing moves you. | Fast travelling within a fraction of a second of touching a guarded door. |
| A second guarded door does nothing while another warning is open. | Press the door again after the first warning closes. | Using a second guarded door while a warning is pending. |
| A guarded door cancels without a message. | Nothing changes in your game. Reinstalling the mod restores the warning. | A damaged or mismatched installation of the mod. |
| An extra arrival notice for an unfamiliar destination. | Press **Continue**. It is a safety reminder, not a block. | An incomplete integration for a third-party mod. |

## Credits

YOU DIED lettering: [You Died SE](https://www.nexusmods.com/skyrimspecialedition/mods/22463) by PhysicsFish, Soulsborne Replacer, with lettering by butidigress.

Death and recovery techniques: [ESO Death and Resurrection](https://github.com/DavidJCobb/tesv-eso-death) by DavidJCobb.


Native release archives include `SOURCE.zip`, their license, and dependency notices. Download the matching archive and the linked CommonLibSSE-NG source archive from [public releases](https://github.com/jdsmith2816/eldersouls/releases). The working development repository is private.
