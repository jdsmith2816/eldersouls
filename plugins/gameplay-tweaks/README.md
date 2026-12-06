# Gameplay Tweaks

Gameplay Tweaks preserves six options from the list's original preset. It changes level-up restoration, wait speed, crafted potion prices, player head tracking, follower detection, and the gold paid to trainers.

## Origin

This is a recreation of [SSE Gameplay Tweaks](https://www.nexusmods.com/skyrimspecialedition/mods/41953) version 5 by meh321 for runtime 1.6.1170. It reads the original `GamePlayTweaks.config.txt`. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 170314 and version `5.0.0.0`. This is not a recreation of every option in the original package. It implements the six features enabled by Gameplay Tweaks - Preset.

## Behavior

The shipped preset has these effects:

- Leveling up does not refill health, magicka, or stamina. Rest restoration remains unchanged.
- Each hour in the sleep or wait menu advances after 0.5 seconds.
- Player-created potion values receive a 0.75 multiplier, with a minimum of one gold. This does not change crafting experience.
- In regular third person, the player's head follows the camera within the configured angles. In dialogue, the head follows the speaker's face. Aiming, casting, certain furniture, and a camera too close to the head suppress tracking.
- Non-teammates cannot detect a sneaking or invisible teammate while both player and teammate are out of combat and the observer cannot detect the player. A bleeding-out teammate can also become undetectable without the out-of-combat requirement. The player-detection requirement still applies.
- Gold paid for training does not enter the trainer's inventory, so you cannot steal that payment back.

These settings do not add stamina costs, unread-book effects, extra arrows, potion restrictions, or other disabled features from the original.

## Configuration

Edit `Data/NetScriptFramework/Plugins/GamePlayTweaks.config.txt`, then restart Skyrim. Keep Gameplay Tweaks - Preset enabled as the winning config provider. Without a config, all six feature switches are false. The table lists every key the recreation reads, including keys that it accepts only in their supported disabled state.

| Key | Type | Source default | Shipped preset | Effect |
|---|---|---|---|---|
| `DisableAutoFullHeal.Enabled` | Boolean | `false` | `true` | Enable restoration suppression. |
| `DisableAutoFullHeal.DisableOnLevelup` | Signed 64-bit integer | `7` | `7` | Bit mask. Health is 1, magicka is 2, and stamina is 4. |
| `DisableAutoFullHeal.DisableOnRest` | Signed 64-bit integer | `7` | `0` | Must leave bits 1, 2, and 4 clear when this feature is enabled. |
| `FasterSleepwaitMenu.Enabled` | Boolean | `false` | `true` | Enable the wait threshold patch. |
| `FasterSleepwaitMenu.SecondsPerHour` | Double | `0.5` | `0.5` | Real seconds per menu hour. |
| `PlayerCreatedPotionCostChange.Enabled` | Boolean | `false` | `true` | Enable the player-created potion value multiplier. |
| `PlayerCreatedPotionCostChange.CostMultiplier` | Double | `1.0` | `0.75` | Multiply a positive generated potion value, truncate, and apply a one-gold minimum. |
| `PlayerHeadTracking.Enabled` | Boolean | `false` | `true` | Enable player head tracking. |
| `PlayerHeadTracking.OnlyRegularThirdPerson` | Boolean | `true` | `true` | Exclude furniture camera mode. |
| `PlayerHeadTracking.DisableAndFixMode` | Boolean | `false` | `false` | Disable tracking and reset the relevant graph flag. |
| `PlayerHeadTracking.HorizontalMinAngle` | Double | `0` | `0` | Minimum horizontal camera angle in degrees. |
| `PlayerHeadTracking.HorizontalMaxAngle` | Double | `95` | `95` | Maximum horizontal camera angle in degrees. |
| `PlayerHeadTracking.VerticalMinAngle` | Double | `0` | `0` | Minimum vertical camera angle in degrees. |
| `PlayerHeadTracking.VerticalMaxAngle` | Double | `80` | `80` | Maximum vertical camera angle in degrees. |
| `PlayerHeadTracking.IFPVCompatibilityDistance` | Double | `50` | `50` | Stop tracking when the camera is closer than this distance to the head. |
| `PlayerHeadTracking.DisableGlobal` | String | Empty | Empty | A nonempty value is unsupported when head tracking is enabled. |
| `TeammateDetection.Enabled` | Boolean | `false` | `true` | Enable teammate detection changes. |
| `TeammateDetection.TeammateUndetectableWhenSneaking` | Boolean | `true` | `true` | Hide a sneaking teammate subject to the gates below. |
| `TeammateDetection.TeammateUndetectableWhenInvis` | Boolean | `true` | `true` | Hide a teammate with an invisibility effect subject to those gates. |
| `TeammateDetection.TeammateUndetectableWhenBleedout` | Boolean | `false` | `true` | Hide a bleeding-out teammate, bypassing the combat gate. |
| `TeammateDetection.TeammateUndetectableWhenFavor` | Boolean | `false` | `false` | Enabling this branch is unsupported. |
| `TeammateDetection.TeammateUndetectableIfPlayerIs` | Boolean | `true` | `true` | Require that this observer cannot detect the player. |
| `TeammateDetection.TeammateUndetectableNoCombat` | Boolean | `true` | `true` | Require player and teammate to be out of combat for sneak and invisibility branches. |
| `TeammateDetection.TeammateUndetectableCheat` | Boolean | `false` | `false` | Enabling this branch is unsupported. |
| `TeammateDetection.TeammateRequiresWeaponOut` | Boolean | `false` | `false` | Enabling this branch is unsupported. |
| `TeammateDetection.TeammateRequiresNotSneaking` | Boolean | `false` | `false` | Enabling this branch is unsupported. |
| `TeammateDetection.UndetectableFaction` | String | Empty | Empty | A nonempty value is unsupported while teammate detection is enabled. |
| `TrainingGoldDisappearsFromNPC.Enabled` | Boolean | `false` | `true` | Suppress the gold transfer to the trainer. |

Keys are case-insensitive. Write `Key = value`, not `Key=value`. Blank lines and lines that start with `#` are skipped. Strings can use matching single or double quotes. Boolean input accepts `true/t/yes/y/1` and `false/f/no/n/0`, without regard to case. Integer masks use decimal `strtoll` parsing. Doubles require a complete, finite `from_chars` value. Invalid values retain the previous or default value. Finite negative numbers are not globally clamped.

If an enabled feature selects an unsupported branch, the plugin refuses all patches and logs the reason. In particular, enabling auto-heal suppression without setting `DisableOnRest = 0` selects an unsupported default. Unknown keys, including all other original feature switches, are ignored rather than implemented.

## Differences from the original and fixes

The six supported features match the original with the list's preset, except where a registered fix states otherwise. Other original features are outside this recreation's scope.

- [`manifest-gameplay-tweaks-recreation-gameplay-tweaks`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Replace the unavailable DLL and retain Gameplay Tweaks - Preset as the configuration provider.
- [`gameplay-tweaks-null-papyrus-vm`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Pass the real VM and stack ID to the detection native without changing detection decisions.
- [`gameplay-tweaks-finite-settings`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Reject non-finite numeric settings and retain the previous or default value.
- [`gameplay-tweaks-defined-potion-conversion`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Define extreme potion-price conversion with the original one-gold result instead of an overflowing C++ cast.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

.NET Script Framework is not required by this DLL. Other head-tracking mods can compete over the player graph and head target. Hooks check expected instructions before patching. Supported existing branches can be chained at callback sites. An unrecognized instruction change refuses the patch set. Better Stealing and the shared main-update helper chain the same update call.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/gameplay-tweaks/src/main.cpp) owns the parser, feature guards, register callbacks, and hook installation. [src/Numbers.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/gameplay-tweaks/src/Numbers.h) owns finite-number parsing and potion-value conversion. [tests/NumbersTest.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/gameplay-tweaks/tests/NumbersTest.cpp) covers malformed numbers, finite extremes, truncation, and overflow parity.

These are the 1.6.1170 patch sites. Each callback runs in the engine caller's thread. The frame callback runs in the main loop. This plugin creates no worker or SKSE task queue.

| Address Library site | Change |
|---|---|
| `41567 + 0x1B8`, `+ 0x1DF`, `+ 0x206` | Remove level-up restoration calls for health, magicka, and stamina selected by the mask. |
| `52667 + 0xC3` | Pass zero gold into the trainer's original transfer call. |
| `14978 + 0x2E`, `+ 0x67`, `+ 0x97` | Multiply generated potion values at the three return paths. |
| `42742 + 0x680` | Set eligible teammate detection to -1000. Calls detection native `54706` and invisibility lookup `34536`. |
| `36564 + 0x3E` | Track pause transitions for head tracking through the chained main-update call. |
| `33025 + 0x4C` | Compute the head target from the camera or dialogue speaker. |
| `40447 + 0x12CA` | Apply the head target during the player update. |
| `52486 + 0x1D0` | Replace the sleep/wait menu's seconds-per-hour comparison. |

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target gameplay-tweaks
	cmake --install plugins/build/gameplay-tweaks --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "Gameplay Tweaks (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

The `gameplay-tweaks` target depends on `gameplay-tweaks-test`, which runs after it is built. To run the existing executable again, use `plugins/build/gameplay-tweaks/gameplay-tweaks-test.exe`.

1. Inspect the logged settings and confirm that the six feature switches are enabled and no scope refusal appears.
2. Level up with depleted attributes. Confirm no full restoration. Rest separately and confirm unchanged rest behavior.
3. Time a short wait, compare a crafted potion value, and train once. Confirm the trainer receives no payment in inventory.
4. Rotate the camera in third person and enter dialogue. Check head tracking and its aiming, furniture, and close-camera exclusions.
5. Test follower sneak, invisibility, and bleedout with the player undetected. Repeat after the observer detects the player and after combat starts.

For address changes, run `python tools/re/audit_ids.py plugins/gameplay-tweaks` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/gameplay-tweaks` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
