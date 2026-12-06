# zxlice BackStab and Parry

zxlice BackStab and Parry adds rear attacks, timed-bash parries, and paired executions to melee combat. Position, weapon type, timing, and the target's attack state determine which move can start.

## Origin

This is a recreation of [zxlice BackStab and Parry SSE](https://www.nexusmods.com/skyrimspecialedition/mods/43436) version 1.1.2 by zxlice for runtime 1.6.1170. It reads the original `conf.ini`. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 178759 and version `1.1.2.0`. The original mod remains below the recreated DLL for its plugin records, animations, Nemesis patches, and behaviors.

## Behavior

A close rear power attack can start a paired backstab against a humanoid. One-handed swords and daggers, two-handed swords, and two-handed axes select their corresponding moves. An eligible rear attack without a paired move can use the original extra-damage back attack, which has a three-second cooldown. Close alignment, similar facing, and a small height difference are required.

Start blocking, then bash inside the timed-bash window while a nearby target attacks you. A successful parry puts a supported humanoid, draugr, skeleton, or falmer into its vulnerable animation. A front-facing power attack within 2.5 seconds can then start an execution. At or above the configured target-level difference, melee parries require the target's actual swing state. The default rule does not allow parrying a melee power attack. A target's bash is not a parry opportunity.

Special hits add weapon-based damage, multiplied by the move's weapon setting and `1 + skill * fGrowthFactor`. The skill is One-Handed or Two-Handed for the equipped right-hand weapon. Each special damage hit also spends the configured stamina. Multi-hit executions retain their original split damage and final-hit handling.

During paired moves, the plugin temporarily grants ghost protection only when it owns that grant. Pre-existing protection remains untouched. Saving releases the temporary grant and an ongoing move can resume it on the next main update.

## Configuration

Edit `Data/SKSE/Plugins/conf.ini`, then restart Skyrim and load a save. The generic filename is the original mod's filename. Do not rename it. The following defaults apply when the file parses successfully but a setting is absent or invalid.

| Section and key | Type | Parsed default | Shipped list | Effect |
|---|---|---|---|---|
| `[Debug] bEnableDebug` | Boolean | `false` | `false` | Enable debug logging. |
| `[Ignore] bEnableOnFollower` | Boolean | `false` | `true` | Permit moves against player teammates. |
| `[Ignore] bEnableBackStab` | Boolean | `true` | `true` | Register the rear-attack listener on save load. |
| `[Ignore] bEnableParry` | Boolean | `true` | `true` | Register the parry listener on save load. |
| `[Parry] iFailedCoolDown` | Integer milliseconds | `2000` | `200` | Failed-attempt cooldown, clamped to 200 through 8000. |
| `[Parry] iTimedBash` | Integer milliseconds | `350` | `1000` | Block-to-bash window, clamped to 200 through 2000. |
| `[Parry] iParryHigherLevelBound` | Integer | `20` | `15` | Target-level difference that requires an actual melee swing, clamped to 0 through 100. |
| `[Parry] bAllowParryPowerAttack` | Boolean | `false` | `false` | Allow the melee power-attack branch. |
| `[Parry] bAllowCameraShake` | Boolean | `true` | `true` | Enable the original parry and special-hit camera shakes. |
| `[Notification] bEnable` | Boolean | `true` | `true` | Show move messages. |
| `[Misc] fGrowthFactor` | Float | `0.02` | `0.01` | Skill-based damage growth, clamped to 0 through 0.1. |
| `[Misc] fStaminaCost` | Float | `40` | `40` | Stamina spent per special damage hit, clamped to 0 through 80. |

Both damage sections read every key below as a float clamped to 0 through 10.

| Key | `[BackStabDamage]` default | Shipped | `[ParryDamage]` default | Shipped |
|---|---|---|---|---|
| `fOneHandSword` | `3` | `3` | `3` | `3` |
| `fOneHandDagger` | `7` | `6` | `3` | `2.5` |
| `fOneHandAxe` | `2.5` | `3` | `3.5` | `3` |
| `fOneHandMace` | `2.5` | `3` | `3.5` | `3` |
| `fTwoHandSword` | `2` | `2.5` | `4` | `3` |
| `fTwoHandAxe` | `2` | `2.5` | `4` | `3.5` |

These four `[Notification]` keys are strings. The source preserves legacy default bytes. The table shows those bytes as hexadecimal escapes rather than assuming an encoding.

| Key | Default bytes | Shipped string |
|---|---|---|
| `onParry` | `\xD5\xD0\xBC\xDC\xB3\xC9\xB9\xA6` | `Parry Success` |
| `onBackStab` | `\xB1\xB3\xB4\xCC` | `Back Stab` |
| `onBackAttack` | `\xBA\xF3\xB1\xB3\xB9\xA5\xBB\xF7` | `Back Attack` |
| `onExecution` | `\xB4\xA6\xBE\xF6` | `Execution` |

Section and key matching is case-insensitive. Boolean input accepts `true/yes/on/1` and `false/no/off/0`. Integers use `strtol` with base detection. Numeric prefixes are accepted even with trailing text. Float input uses `strtof` and then the field's clamp. Duplicate keys join with newlines. Indented lines continue the preceding value. Inline semicolon comments require preceding whitespace.

If the file cannot open or has a syntax error, the whole parsed file is rejected. Initial defaults then remain, including zero for all damage multipliers and an 800 ms timed-bash window. This differs from the successful-parse fallbacks above. Check the log rather than treating an unreadable file as a normal default preset.

## Differences from the original and fixes

Mechanics match the original except where a registered fix below states otherwise.

- [`manifest-zxlice-backstab-and-parry-recreation-zxlice-backstab-and-parry`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Replace the DLL under its original name and retain the original animation and Nemesis resources.
- [`zxlice-backstab-null-papyrus-vm`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Pass the real VM to relocated natives and skip pushes to absent or no-longer-high-process targets.
- [`zxlice-backstab-animation-thread-dispatch`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Queue owned animation-event snapshots and process combat mutations in the main update instead of animation workers.
- [`zxlice-backstab-owned-ghost-lifecycle`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Track temporary ghost ownership, release it across save/load boundaries, and preserve other sources of protection.
- [`zxlice-backstab-audio-descriptor-boundary`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Require the audio manager and selected sound descriptor before requesting a sound handle.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

Keep `zxlice backstab and parry.esp`, the original animations and behavior patches, the generated Nemesis output, and `conf.ini`. Native load setup resolves protection spell `0x803` and damage spell `0x805` from that plugin. It also requires the Skyrim sneak-attack sound record. Missing records or the first player graph prevent listener registration and produce a log message. Registration follows a game-load event, so test by loading a save rather than only starting a new character.

The original page warns that Combat Gameplay Overhaul conflicts with paired two-handed animations. Draugr behavior replacements need the original compatibility patch or equivalent winning behavior support. Retimed Hit Frames is recommended by the original author for bash timing, not required by the DLL. Do not assume that a timed-block mod supplies the animation events this plugin needs.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/zxlice-backstab-parry/src/main.cpp) contains the original-style INI reader, move selection, rear and parry state, native calls, and lifecycle listeners. [src/GhostState.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/zxlice-backstab-parry/src/GhostState.h) owns the temporary ghost grant. [tests/GhostStateTest.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/zxlice-backstab-parry/tests/GhostStateTest.cpp) covers save suspension, resumed protection, load reset, and external grants.

Animation callbacks can run on engine job threads. They copy tags, timestamps, killmove state, and session identity into [the shared queue](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/MainThreadQueue.h). `Frame` drains the queue at Address Library ID `36564 + 0x3E` on 1.6.1170. This is the only instruction hook. Combat, damage, camera, and push mutations run there, not in SKSE tasks. Load, new-game, and main-menu boundaries discard old-session events.

The following 1.6.1170 Address Library IDs are relocated helpers, not additional patched instructions.

| IDs | Use |
|---|---|
| `55747`, `55494`, `56213`, `54660` | Cast spells, shake the camera, push a high-process actor, and damage an actor value. |
| `55462`, `56170` | Find a nearby actor and measure distance. |
| `21741`, `21742` | Read attack and power-attack conditions. |
| `37276` | Apply the plugin-owned ghost state. |

The Papyrus helpers receive the engine VM and stack ID zero. Save messaging removes an owned ghost grant before serialization and schedules its possible resumption through the next main update.

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target zxlice-backstab-parry
	cmake --install plugins/build/zxlice-backstab-parry --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "zxlice BackStab and Parry (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

The `zxlice-backstab-parry` target depends on `zxlice-backstab-parry-test`, which runs after it is built. To run the existing executable again, use `plugins/build/zxlice-backstab-parry/zxlice-backstab-parry-test.exe`.

1. Load a disposable combat save and confirm `Registered enabled sinks on first player graph.` in the log.
2. Test a rear power attack, an unsupported paired rear weapon, a timed-bash parry, and a power-attack execution. Test humanoid, draugr, skeleton, and falmer behavior support.
3. Check follower permission, stamina cost, notification text, cooldowns, and the higher-level swing restriction against the shipped INI.
4. Save during a paired move, reload, and return to the main menu. Confirm normal vulnerability afterward and preservation of protection granted by another source.
5. Leave a target's cell before a delayed push. Confirm no stale push or old-session combat event mutates the next save.

For address changes, run `python tools/re/audit_ids.py plugins/zxlice-backstab-parry` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/zxlice-backstab-parry` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
