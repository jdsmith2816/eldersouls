# Stagger Direction Fix

Stagger Direction Fix makes a magic-effect stagger use the caster's direction. A hit from behind can make the target stagger forward instead of using the engine's default backward direction. It does not change stagger strength.

## Origin

This is a recreation of [Stagger Direction Fix - SSE](https://www.nexusmods.com/skyrimspecialedition/mods/43339) version 2.02a by Maxsu and NickaNak for runtime 1.6.1170. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 192672 and records version `f2.02a`. There is no original config to read. The original mod remains installed for its `msdf` Nemesis patch and generated behavior support.

This preserves the direction-only fix. It does not substitute Stagger Effect Fix, which also changes magnitude. The recorded NG port at Nexus 69291 is hidden and unlicensed.

## Behavior

When a living actor receives a magic effect with the Stagger archetype, the plugin records the caster's bearing relative to that actor. Both references must have loaded 3D. A self-cast effect records zero because there is no separate attack source.

When the engine later writes exactly zero to a graph's `staggerDirection`, the plugin substitutes the recorded value. Nonzero writes keep their original value. This covers spells, shouts, and other attacks that apply the Stagger archetype. It does not infer the source of an unrelated self-cast stagger.

The behavior graph must declare `Maxsu_modifiedStaggerDirection`. The original Nemesis patch supplies that variable, including support for vanilla creature graphs. Without the variable, the plugin cannot record or substitute the direction.

## Configuration

There is no INI or other configuration file. Keep the original `msdf` behavior patch enabled in the generated behaviors. Do not replace this version's Nemesis requirement with the Behavior Data Injector requirement of the later upstream 2.02b release.

## Differences from the original and fixes

Mechanics match the original except where the registered entry states otherwise.

- [`manifest-stagger-direction-fix-recreation-stagger-direction-fix`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Recreate the direction-only DLL for 1.6.1170 and retain the original msdf Nemesis patch instead of a magnitude-changing replacement.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

Keep the original mod's `msdf` Nemesis patch and compatible generated behaviors. A custom graph needs the stored-direction variable. Mods that overwrite the two setter call sites or change the meaning of `staggerDirection` can conflict. Installation checks both sites before changing either. A byte mismatch refuses the hooks.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/stagger-direction-fix/src/main.cpp) contains the bearing calculation, magic-effect event sink, graph-variable cache writes, and guarded per-graph setter hooks. The log name is `MaxsuStaggerDirFix`, and the output DLL is `MaxsuStaggerDirFix.dll`.

| 1.6.1170 Address Library site | Purpose |
|---|---|
| `32933 + 0xC5` | Intercept the per-graph float setter in the graph-holder path used by actor stagger and animation-variable writes. |
| `54814 + 0xF1` | Intercept the inlined per-graph setter in the dependent-manager path used by subgraph writes. |

The event sink runs on the engine event's caller thread. The setter wrapper runs on the thread that sets the graph variable. The plugin does not queue either operation to an SKSE task or spawn a worker. Cache writes hold the graph manager's update lock and then its graph-cache lock, where present. A missing variable, graph manager, or cache entry causes no write. The stored bearing is a clockwise fraction of a turn, with 0 ahead, 0.25 right, and 0.5 behind.

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target stagger-direction-fix
	cmake --install plugins/build/stagger-direction-fix --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "Stagger Direction Fix (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

This plugin has no standalone C++ test target.

1. Confirm the log reports `Hooked 2 per-graph float setter calls.` on 1.6.1170.
2. Apply a stagger-archetype effect to a living target from the front, side, and rear. Confirm that its animation direction follows the source.
3. Repeat with a vanilla creature graph, a self-cast stagger, and a nonzero explicit direction. Confirm unchanged stagger magnitude and preserved nonzero directions.
4. If a custom creature fails, inspect its generated graph for `Maxsu_modifiedStaggerDirection` before changing native code.

For address changes, run `python tools/re/audit_ids.py plugins/stagger-direction-fix` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/stagger-direction-fix` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
