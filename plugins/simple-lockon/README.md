# Simple Lock-On

Simple Lock-On keeps the camera aimed at a selected actor and shows that actor's name and reticle. Press the hotkey again to release the camera. The list binds the hotkey to mouse button 4.

## Origin

This is a recreation of [Simple Lock-On SE](https://www.nexusmods.com/skyrimspecialedition/mods/18086) version 1.0.2, credited to himika, for runtime 1.6.1170. The SE page describes it as a simplified version of himika's original lock-on mod and identifies its uploader as User_48928348. It reads the original `SimpleLockOn.ini` and uses the original `SimpleLockOn.swf`. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 57965 and version `1.0.2.0`.

## Behavior

The hotkey selects a loaded, living, non-child actor in view with line of sight. It chooses the eligible actor nearest the camera's aim by angle, not the actor nearest your character. The configured distance limit applies when selecting a target.

While locked, ordinary look input is disabled. The camera turns toward the target and the reticle follows the target's body-part aim point. If that point is unavailable, the plugin uses the actor's look position. The hotkey toggles the lock off rather than cycling targets.

You cannot start a lock while mounted, in furniture, in a killmove, in dialogue, in free camera, during text entry, or in the checked menu modes. Dialogue suspends camera updates. Pausing or cursor menus hide the reticle and restore it after those menus close. Target death, missing target 3D, a player killmove, player death, and the relevant loading-menu close release the lock.

## Configuration

Edit `Data/SKSE/Plugins/SimpleLockOn.ini`, beside the DLL, then restart Skyrim. Every key is in `[Settings]`. There is no MCM. Values are read with Windows `GetPrivateProfileIntW`. Boolean settings use zero for false and any nonzero integer for true.

| Key | Type | Source default | Shipped list | Effect |
|---|---|---|---|---|
| `uHotKey` | Unsigned integer input code | `42` | `259` | Default is Left Shift. The list uses mouse button 4. |
| `bOnlyHostile` | Integer boolean | `1` | `0` | If nonzero, select only actors hostile to the player. |
| `bEssentialActor` | Integer boolean | `1` | `0` | If nonzero, exclude essential actors. Despite the key's name, zero permits them. |
| `uMaxDistance` | Unsigned integer | `2048` | Absent, so `2048` | Maximum selection distance in game units, with a minimum of 2048. |

Keyboard codes use DirectInput scan codes. Mouse codes add 256 to the button index. Gamepad buttons map to codes 266 through 281. Unsupported device codes do not activate the hotkey.

The console command `SetLockOnVariable`, or `setlockonvar`, changes a supported setting immediately and writes it back to the INI. For example:

```text
	setlockonvar uHotKey 259
	setlockonvar bOnlyHostile 0
	setlockonvar bEssentialActor 0
	setlockonvar uMaxDistance 2048
```

The command normalizes booleans and clamps distance to at least 2048. Use the original initial `b` or `u` prefix in setting names. The remaining name comparison is case-insensitive.

## Differences from the original and fixes

Mechanics match the original except where a registered fix below states otherwise.

- [`manifest-simple-lock-on-recreation-simple-lock-on`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Replace the DLL under its original name and retain the original mod below it for the SWF and INI.
- [`simple-lockon-main-thread-death-close`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Defer a worker-origin player-death close request to the main loop before changing camera and look state.
- [`simple-lockon-missing-movie-refusal`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Do not show an unloaded movie or disable looking when the original SWF is missing.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

Keep the original mod enabled below the recreation for `Interface/SimpleLockOn.swf` and `SKSE/Plugins/SimpleLockOn.ini`. Without a loaded movie, the lock hotkey does nothing. Other camera-lock or look-input mods can compete over the same state. The original SE page lists HDT as incompatible. That historical warning is not a compatibility test of current physics plugins.

The plugin replaces the unused `ToggleESRAM` console command entry with its settings command. A mod that reuses that entry can conflict. Camera and lifecycle hook bytes must match before the plugin installs.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/simple-lockon/src/main.cpp) contains the menu singleton, target selection, camera geometry, input mapping, console command, and lifecycle hooks. [the shared update helper](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/MainThreadQueue.h) supplies the chained main-loop callback for death-close requests. There are no per-plugin support headers or standalone C++ tests.

| 1.6.1170 Address Library site | Purpose and execution |
|---|---|
| `40447 + 0x982` | Update the camera and reticle in the player's camera update. |
| `36545 + 0xD7F` | Capture the player-controls singleton and subscribe input, death, and menu listeners during controls setup. |
| `42337 + 0x21` | Unsubscribe listeners during controls teardown. |
| `36564 + 0x3E` | Drain the atomic player-death close request on the main loop. |

The setup hook checks its store destination against singleton ID `400864`. IDs `403436` and `403437` are menu-state gates. ID `381594` gates camera rotation during interpolation. Input and menu callbacks run in their engine dispatch context. A death callback only sets an atomic request because it can arrive on a worker. No detached worker or SKSE task performs the close.

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target simple-lockon
	cmake --install plugins/build/simple-lockon --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "Simple Lock-On (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

This plugin has no standalone C++ test target.

1. Confirm that the original SWF and INI win at their virtual paths and that the log has no hook-byte refusal.
2. Press mouse button 4 near visible actors. Confirm selection by aim, a named reticle, camera tracking, and release on the second press.
3. Check the hostile and essential filters with their INI or console switches. Test first person, third person, a paused menu, dialogue, target death, player death, and save loading.
4. In a disposable profile, hide the SWF and restart. Confirm that the hotkey does not lock the camera or create an empty menu.

For address changes, run `python tools/re/audit_ids.py plugins/simple-lockon` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/simple-lockon` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
