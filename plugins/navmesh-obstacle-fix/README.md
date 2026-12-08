# Navmesh obstacle fix

This plugin repairs a Skyrim engine bug that can crash the game after you quit to the main menu and load a save in the same session. It changes no navmesh record and no NPC behavior.

## Behavior

A door or another moving object cuts a hole in the navmesh, the mesh that NPCs walk on. The engine prepares each cut on a worker thread and applies it up to half a second later.

When you quit to the main menu, the engine removes every cut from the navmesh in memory. If a prepared cut still waits at that moment, the removal shrinks the navmesh without restoring the links between its triangles. The damaged navmesh stays in memory until the game exits. A later NPC path search in that cell can follow a link past the end of the navmesh and crash at `SkyrimSE.exe+11C2F56`.

The plugin applies every waiting cut before the engine removes the cuts. The engine's own console command for reloading a plugin uses the same order.

## Configuration

The DLL reads no configuration file and has no settings. `ElderSoulsNavmeshObstacleFix.log` gets one line for each game reset. The line gives the number of cuts that waited and the time the plugin took to apply them.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. Other runtimes are rejected. The plugin installs only when the audited call site still calls the engine's obstacle reset. It refuses to install when another plugin has replaced that call.


Native release archives include `SOURCE.zip`, their license, and dependency notices. Download the matching archive and the linked CommonLibSSE-NG source archive from [public releases](https://github.com/jdsmith2816/eldersouls/releases). The working development repository is private.
