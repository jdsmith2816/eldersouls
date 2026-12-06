# Menu camera prototype

This dev-only plugin lets the main-menu diorama show more of the scene on wider screens.
It preserves the stock projection at 16:9 and narrower aspects.
On wider screens, it preserves the current camera FOV's 16:9 vertical extent and expands the horizontal extent.
It leaves the camera's near and far planes unchanged.

The plugin patches only MistMenu's four FOV calls on Skyrim 1.6.1170.
Inventory, map, and world cameras are outside those hooks.
Loading screens also use MistMenu, so they receive the same horizontal expansion.
The list's TESG illustration planes were captured unclipped at 32:9.
A vanilla 3D loading model would also receive Hor+, inferred from the hook scope rather than a captured example.
That loading-screen effect is intentional for this dev prototype, not a release behavior change.

[Dev profile setup](../../docs/agents/dev-profiles.md#menu-camera) installs the separate `Elder Souls Menu Camera (dev)` mod only for the Vista and Bonfire diorama profiles.
The compiler excludes the mod and rejects a release profile that enables it.
The plugin remains dev-only until the curator approves a diorama, after which its code moves into the Elder Souls UI DLL.
