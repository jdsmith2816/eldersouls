# Menu camera prototype

This dev-only plugin lets the main-menu diorama show more of the scene on wider screens.
It preserves the stock projection at 16:9 and narrower aspects.
On wider screens, it preserves the current camera FOV's 16:9 vertical extent and expands the horizontal extent.
It leaves the camera's near and far planes unchanged.
It also removes MistMenu's extra model-scale and position-offset multipliers, `(16:9) / aspect`, on wider screens.
The logo therefore keeps its 16:9 scale and placement instead of shrinking and moving at 32:9.
The stock aspect branches already skip both multipliers at 16:9 and narrower aspects.

The plugin patches only MistMenu's four FOV calls, wide-aspect scale multiply, and wide-aspect offset branch on Skyrim 1.6.1170.
Inventory, map, and world cameras are outside those hooks.
Loading screens also use MistMenu, so they receive the same horizontal expansion and retain their 16:9 model scale and position offsets.
The list's TESG illustration planes were captured unclipped at 32:9.
A vanilla 3D loading model would also receive Hor+, inferred from the hook scope rather than a captured example.
That loading-screen effect is intentional for this dev prototype, not a release behavior change.

The scale patch replaces `mulss xmm6, xmm7` at Address Library ID 52322 + `0x3CA` with four NOPs.
The offset patch changes the conditional jump at ID 52322 + `0xBC` to an unconditional jump over the offset multiplies.
The matching 1.5.97 setup function is ID 51459; that version has neither aspect adjustment.
The plugin runs only on 1.6.1170 and validates both aspect instructions and all four calls before writing any patch.
Run `python -m unittest discover -s plugins/menu-camera/tests` to check both aspect branches against the local 1.6.1170 image.

[Dev profile setup](../../docs/agents/dev-profiles.md#menu-camera) installs the separate `Elder Souls Menu Camera (dev)` mod only for the Vista and Bonfire diorama profiles.
The compiler excludes the mod and rejects a release profile that enables it.
The plugin remains dev-only until the curator approves a diorama, after which its code moves into the Elder Souls UI DLL.
