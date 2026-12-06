# Water material fix

Fixes an engine use after free in Skyrim SE 1.6.1170. The engine's registered water normals and reflections objects can outlive the shader properties that own their materials. Water normals then write scroll offsets through a freed pointer. Issue [#229](https://github.com/jdsmith2816/eldersouls/issues/229) includes a captured instance behind Classic's save corruption.

Each `TESWaterNormals::waterMaterial` and `TESWaterReflections::waterMaterial` now owns one counted material reference. The plugin takes it on the creating path and releases it through the engine material cache after the holder's original destructor. It does not change water records, textures, scroll speeds, or holder collection. An orphan can retain its material and textures until the engine collects it. Water continues to scroll in the orphan case instead of corrupting memory.

The plugin supports only 1.6.1170. It checks both material store instructions, call opcodes and targets, and deleting-destructor slots before changing anything. A mismatch refuses installation and writes a critical log entry. The log is `ElderSoulsWaterMaterialFix.log`; its `held`, `released`, `duplicate`, `missing`, `null`, and `live` counters describe ownership. `released` counts cache-release calls. The engine disables that release during process shutdown.

## Build and installation

Build target `water-material-fix` in the existing `plugins/build` tree. Stage `plugins/build/water-material-fix/ElderSoulsWaterMaterialFix.dll` into `plugins/dist/ElderSoulsWaterMaterialFix/SKSE/Plugins`. The scoped bookkeeping and hook-target test is target `water-material-fix-test`.

The upgrade manifest installs the mod `Elder Souls - Water Material Fix` in `1. Elder Souls` and `Dev - Classic`. It is list-owned source, packaged by `tools/wabbajack/package_assets.py` with the same `host-authored` policy as recreated DLLs. The installed DLL becomes a GitHub release asset named `Elder-Souls---Water-Material-Fix-001-<content-fingerprint>.7z` under the chosen release tag. The generated HTTP download meta points at that asset. No third-party native DLL is redistributed.

## Compatibility and credit

The ownership rule for reflections was independently documented by [grymmoires' Skyrim Water Reflections Engine Fix](https://github.com/grymmoires/Skyrim-Water-Reflections-Engine-Fix), Nexus 185419, MIT license. This implementation also repairs normals and uses the cache release so the cache cannot retain a freed material entry. It does not use the upstream plugin's code.

Classic does not install the upstream fix. This plugin warns if `WaterReflectionsEngineFix.dll` is loaded. The dev-only WaterWatch can install before or after this plugin; the shared call and destructor chain only to the audited engine function or a target within the expected loaded peer DLL. Other changed targets refuse installation.
