# Water material fix

This plugin repairs a Skyrim engine use after free that can corrupt memory and cause crashes during saving, Papyrus string processing, or physics. It does not change water records or normal rendering parameters.

## Origin

This is an Elder Souls engine repair for runtime 1.6.1170, not a recreation. Issue [#229](https://github.com/jdsmith2816/eldersouls/issues/229) records a water-normal holder that survived LOD teardown and wrote through a freed material.

[grymmoires' Skyrim Water Reflections Engine Fix](https://github.com/grymmoires/Skyrim-Water-Reflections-Engine-Fix), also on [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/185419), independently documents the reflections ownership problem under the MIT license. This implementation does not use that plugin's code and also repairs normals.

## Behavior

Each registered normals or reflections holder owns one counted material reference. The plugin retains that reference at creation and releases it through the engine material cache after the holder's original destructor finishes.

An orphan holder can retain its material and textures until the engine collects it. Its water continues to scroll instead of writing into reused memory. Textures, scroll speeds, and holder collection remain unchanged.

## Configuration

The DLL reads no configuration file and has no settings. `ElderSoulsWaterMaterialFix.log` reports `held`, `released`, `duplicate`, `missing`, `null`, and `live` ownership counters. `released` counts cache-release calls. The engine makes that release a no-op during process shutdown.

## Differences and fixes

- [engine-water-material-holder-ownership](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) gives both water holders counted cache references and refuses changed hook sites.

This repair changes ownership, not gameplay mechanics. There is no original mod whose settings it replaces.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. Other runtimes are rejected. Both material stores, call targets, and destructor slots must match before installation.

Do not install `WaterReflectionsEngineFix.dll` alongside this plugin. The DLL logs a warning if it finds that module. Dev-only [VM Watch](../vm-watch/README.md) can load before or after this fix. Their shared hooks accept only the audited engine target or a target inside the expected loaded peer DLL. Unrecognized hooks refuse installation.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/water-material-fix/src/main.cpp) installs the hooks. `src/Ownership.h` holds the locked holder-to-material bookkeeping. The shared [WaterHookTarget.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/WaterHookTarget.h) validates peer targets and SKSE relays.

| Address Library site on 1.6.1170 | Purpose |
|---|---|
| `32179 + 0xA04`, calling `32170` | Retain the normals material before its initial update. |
| `32179 + 0x770`, calling `32158` | Retain the reflections material after construction. |
| `TESWaterNormals` vtable slot 0, expected `32254` | Release the retained reference after destruction. |
| `TESWaterReflections` vtable slot 0, expected `32256` | Release the retained reference after destruction. |
| `32179 + 0x96C`, `32158 + 0x8F` | Validate material stores at holder offsets `0x28` and `0x40`. |
| `107720`, cache singleton `403555` | Release through the engine material cache. |

Installation runs at SKSE load. Hooks execute synchronously on their engine caller's thread, including destruction paths. There is no deferred SKSE task or main-loop queue. The ownership map is mutex-protected.

From an x64 Visual Studio 2022 developer prompt at the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target water-material-fix
	cmake --install plugins/build/water-material-fix --prefix plugins/dist
```

Do not run `plugins/build.cmd`. Serialize builds with `plugins/.build.lock`. With MO2 closed, install through:

```text
	python tools/upgrade/apply.py --only "Elder Souls - Water Material Fix"
```

Build `water-material-fix-test` and run `plugins/build/water-material-fix/water-material-fix-test.exe` for ownership and hook-target checks. In a disposable dev profile, cross water and LOD boundaries, save and reload, and inspect the log counters and crash output. Check both load orders with WaterWatch when changing their shared hooks. A successful launch alone does not prove the stale-write case.

The manifest installs this mod in the release and development profiles. The asset packager publishes the list-owned DLL, not a third-party native binary.
