# Water material fix

This plugin repairs a Skyrim engine use after free that can corrupt memory and cause crashes during saving, Papyrus string processing, or physics. It does not change water records or normal rendering parameters.

## Credits

Related work: [Skyrim Water Reflections Engine Fix](https://github.com/grymmoires/Skyrim-Water-Reflections-Engine-Fix) by grymmoires, also on [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/185419).

## Behavior

Each registered normals or reflections holder owns one counted material reference. The plugin retains that reference at creation and releases it through the engine material cache after the holder's original destructor finishes.

An orphan holder can retain its material and textures until the engine collects it. Its water continues to scroll instead of writing into reused memory. Textures, scroll speeds, and holder collection remain unchanged.

## Configuration

The DLL reads no configuration file and has no settings. `ElderSoulsWaterMaterialFix.log` reports `held`, `released`, `duplicate`, `missing`, `null`, and `live` ownership counters. `released` counts cache-release calls. The engine makes that release a no-op during process shutdown.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. Other runtimes are rejected. Both material stores, call targets, and destructor slots must match before installation.

Do not install `WaterReflectionsEngineFix.dll` alongside this plugin. The DLL logs a warning if it finds that module. Their shared hooks accept only the audited engine target or a target inside the expected loaded peer DLL. Unrecognized hooks refuse installation.


Native release archives include `SOURCE.zip`, their license, and dependency notices. Download the matching archive and the linked CommonLibSSE-NG source archive from [public releases](https://github.com/jdsmith2816/eldersouls/releases). The working development repository is private.
