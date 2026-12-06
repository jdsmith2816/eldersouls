# zxlice hitStop

zxlice hitStop briefly slows your weapon animation when a melee hit lands. Optional camera shake adds feedback when you hit or take a hit. The plugin does not pause the whole game.

## Origin

This is a recreation of [zxlice hitStop SSE](https://www.nexusmods.com/skyrimspecialedition/mods/42811) version 0.9.3a by zxlice for runtime 1.6.1170. It reads the original `hitStop.ini`. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 174342 and records version `0.9.3.0a`. The original mod remains below the recreated DLL for its configuration and Nemesis resources.

## Behavior

The plugin processes hit events that involve the player. It excludes projectiles and bow, staff, or crossbow weapon sources. A hit needs a resolvable source form. The first-person switch controls both slowdown and camera feedback.

When you hit another actor, a qualifying normal or power attack temporarily changes both player weapon-speed base values. Bashes, blocked normal attacks, and non-actor pairs do not start slowdown. Camera shake is evaluated before those slowdown exclusions. An active slowdown ignores further hit events instead of extending its duration.

With the shipped list, a normal hit lasts 140 ms and a power hit lasts 195 ms. First-person feedback is enabled. Only player-caused power hits shake the camera. Incoming-hit shake and normal outgoing-hit shake are disabled.

At expiry, the plugin restores each hand's captured base value if that value still belongs to its slowdown. A different value written by another mod remains untouched. Save and load boundaries cancel pending hits and restore active slowdown. Successful loading also repairs an old save only when both hands have exactly the same recognized hitStop slowdown signature.

## Configuration

Edit `Data/SKSE/Plugins/hitStop.ini`, then restart Skyrim. The source registers `zxlice_update_hitstop.ReadIni` for the original optional configuration refresher. The DLL alone does not add a console refresh command.

| Section and key | Type | Parsed default | Shipped list | Effect |
|---|---|---|---|---|
| `[SlowTime] iPowerAttack` | Integer milliseconds | `145` | `195` | Power-attack slowdown duration, clamped to 0 through 400. |
| `[SlowTime] iNormalAttack` | Integer milliseconds | `95` | `140` | Normal-attack slowdown duration, clamped to 0 through 400. |
| `[Camera] bEnableIn1stPerson` | Boolean | `false` | `true` | Permit the entire hit-feedback handler in first person. |
| `[PlayerCameraShake] bEnablePlayerPowerAttack` | Boolean | `false` | `true` | Shake for a player-caused power hit. |
| `[PlayerCameraShake] fPlayerPowShakeDuration` | Float seconds | `0.5` | `0.7` | Outgoing power-hit shake duration. |
| `[PlayerCameraShake] fPlayerPowShakeStrength` | Float | `0.5` | `0.5` | Outgoing power-hit shake strength. |
| `[PlayerCameraShake] bEnablePlayerNormalAttack` | Boolean | `false` | `false` | Shake for a player-caused normal hit. |
| `[PlayerCameraShake] fPlayerNrmShakeDuration` | Float seconds | `0.2` | `0.3` | Outgoing normal-hit shake duration. |
| `[PlayerCameraShake] fPlayerNrmShakeStrength` | Float | `0.2` | `0.2` | Outgoing normal-hit shake strength. |
| `[TargetCameraShake] bEnableTargetPowerAttack` | Boolean | `false` | `false` | Shake when the player takes a power hit. |
| `[TargetCameraShake] fTargetPowShakeDuration` | Float seconds | `0.4` | `0.8` | Incoming power-hit shake duration. |
| `[TargetCameraShake] fTargetPowShakeStrength` | Float | `0.4` | `0.5` | Incoming power-hit shake strength. |
| `[TargetCameraShake] bEnableTargetNormalAttack` | Boolean | `false` | `false` | Shake when the player takes a normal hit. |
| `[TargetCameraShake] fTargetNrmShakeDuration` | Float seconds | `0.2` | `0.3` | Incoming normal-hit shake duration. |
| `[TargetCameraShake] fTargetNrmShakeStrength` | Float | `0.2` | `0.2` | Incoming normal-hit shake strength. |

INIReader handles section and key matching without regard to case. Boolean values accept `true/yes/on/1` and `false/no/off/0`. Float input uses `strtof`, accepts a numeric prefix, and falls back for missing or non-finite numbers. Every float is clamped to 0 through 1, including durations. A zero duration is passed to the engine unchanged.

A file-open or parse error logs `Can't load hitStop.ini` and retains the current configuration. On the first load, that means 145 and 95 ms, first-person feedback disabled, all shakes disabled, and zero shake strengths and durations. A later failed refresh keeps the last successful configuration.

## Differences from the original and fixes

Mechanics match the original except where a registered fix below states otherwise.

- [`manifest-zxlice-hitstop-recreation-zxlice-hitstop`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Replace the DLL under its original name while retaining the original INI and Nemesis resources.
- [`zxlice-hitstop-null-papyrus-vm`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Pass the engine VM and stack ID zero to camera shake while preserving its original null source.
- [`zxlice-hitstop-save-slowdown`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Restore captured per-hand values across save/load boundaries, cancel stale timers, and repair only exact paired old-save signatures.
- [`zxlice-hitstop-main-thread-dispatch`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Process owned hit snapshots and timer restoration tokens in the main loop rather than engine or timer workers.
- [`zxlice-hitstop-finite-camera-settings`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Use each field's existing default for non-finite camera settings before clamping.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

Keep the original `hitStop.ini` and any original Nemesis resources used by the generated behavior output. The optional refresher is not needed for startup configuration. Custom animation behavior needs an in-game check because hit timing comes from engine hit events. The original author recommends Retimed Hit Frames for that timing.

The recreation captures nonzero base-speed values rather than assuming zero on restoration. It preserves a different base value written during slowdown, but it cannot distinguish another mod's write of exactly the same temporary value. Multiple hit-stop effects can overlap, so their apparent duration need not match this INI alone.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/zxlice-hitstop/src/main.cpp) owns INI loading, hit snapshots, camera calls, lifecycle messages, and the timer. [src/SpeedState.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/zxlice-hitstop/src/SpeedState.h) owns per-hand restoration, token identity, and old-save signature repair. [tests/SpeedStateTest.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/zxlice-hitstop/tests/SpeedStateTest.cpp) checks baseline restoration, stale tokens, external writes, and exact paired signatures.

The only patched instruction site is the chained main-update call at Address Library ID `36564 + 0x3E` on 1.6.1170, through [the shared queue and update helper](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/MainThreadQueue.h). The relocated camera-shake helper is ID `55494`, not an instruction patch. It receives the engine VM, stack ID zero, and a null source to use the player's position.

Hit events can arrive on animation workers. The listener captures settings, event flags, type checks, and session identity without retaining engine pointers. The main-loop callback performs camera and actor-value writes. A detached worker only waits on a condition variable until the deadline and queues a restoration token. It does not call the engine. The plugin does not use SKSE AddTask as a main-thread guarantee. Save/load messaging restores state at the lifecycle boundary.

Temporary base values are -0.85 for normal attacks and -0.9 for power attacks. If the effective weapon-speed value remains negative, the plugin adds one to that temporary value. Old-save repair recognizes only the exact paired values produced by those two paths.

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target zxlice-hitstop
	cmake --install plugins/build/zxlice-hitstop --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "zxlice hitStop (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

The `zxlice-hitstop` target depends on `zxlice-hitstop-test`, which runs after it is built. To run the existing executable again, use `plugins/build/zxlice-hitstop/zxlice-hitstop-test.exe`.

1. Confirm the logged configuration matches the shipped INI. Test normal and power melee hits in first and third person.
2. Test a bash, a blocked normal hit, a projectile, and an incoming hit. Confirm slowdown exclusions and the configured shake choices separately.
3. Save during slowdown, reload, and trigger another hit. Confirm normal speed returns and no old timer restores over the new hit.
4. Test distinct per-hand base values and a different value written during slowdown. Confirm restoration preserves those values.
5. Check old-save repair with exact paired signatures and with nearby or single-hand values. Only the exact paired signatures should be repaired.

For address changes, run `python tools/re/audit_ids.py plugins/zxlice-hitstop` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/zxlice-hitstop` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
