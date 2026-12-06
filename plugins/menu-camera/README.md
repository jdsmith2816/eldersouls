# Menu camera prototype

This dev-only plugin expands the main-menu diorama horizontally on wide screens. It is not part of the shipped UI.

## Origin

This is an Elder Souls prototype for the Vista and Bonfire diorama profiles, not a recreation of another mod. The [manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml#L267) limits its installation to those profiles.

## Behavior

At 16:9 and narrower aspects, the projection stays unchanged. On wider screens, the plugin preserves the current FOV's 16:9 vertical extent and expands its horizontal extent. Near and far planes stay unchanged.

It removes MistMenu's extra wide-aspect model scale and position-offset multipliers. The logo retains its 16:9 scale and placement instead of shrinking and moving.

Loading screens also use MistMenu and receive these changes. The list's illustration planes were captured unclipped at 32:9. Expansion of vanilla 3D loading models is inferred from the hook scope, not a captured example. Inventory, map, and world cameras are outside these hooks.

During main-menu entry, a MistMenu `PostDisplay` hook clears the window's render target to black after the scene draws normally. The plugin hands that cover to the start-menu movie through `_root.ESMenuPending()`. In `auto` mode, it invokes `_root.ESMenuReady()` 250 milliseconds after the later of the first movie update and the detected ENB's first EndFrame with valid render information. The movie owns the fade and its failure timeout. These function names do not depend on a renderer. No scene node, material, or culling flag is changed.

## Configuration

`Data/SKSE/Plugins/ElderSoulsMenuCamera.ini` selects `[MenuFade] Mode`. The default is `auto`, which detects ENB through its runtime exports without linking it. Without compatible ENB exports, the hold is 250 milliseconds. `timed` always uses that fixed hold. `off` signals ready on the first menu update. Unknown mode values use `auto`. These settings do not change the camera hooks.

## Differences and fixes

There is no original mod to match and no registered fix for this prototype. Its loading-screen changes remain dev-only.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. The DLL rejects other runtimes. A changed FOV call or aspect instruction refuses installation before any patch is written.

Other plugins that replace the same MistMenu calls or instructions conflict. The release compiler excludes this mod and rejects a release profile that enables it. See [dev profile setup](https://github.com/jdsmith2816/eldersouls/blob/main/docs/agents/dev-profiles.md#menu-camera).

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/menu-camera/src/main.cpp) contains the DLL hooks. Installation runs at SKSE load. The camera callbacks execute inline on MistMenu's UI camera path. A main-menu `PostCreate` hook resets fade state and re-arms the cover for each movie. Its `AdvanceMovie` hook invokes the movie functions on the UI thread. The ENB callback passes only an atomic timestamp to that thread. The startup cover ends on movie handoff or a direct load/new-game message. Legacy movies without the handoff method end the native cover after the 250-millisecond hold.

The log records cover arm/disarm ticks and the released state at pre-load/new-game messages. A loaded player does not imply that the game's loading fade has finished.

| Address Library site on 1.6.1170 | Patch |
|---|---|
| `52310 + 0x99`, `52311 + 0x7F`, `52323 + 0xA2`, `52325 + 0x35` | Wrap calls to FOV setter `52742` for thumbstick, mouse, setup, and adjustment. |
| `52322 + 0x3CA` | Replace `mulss xmm6, xmm7` with four NOPs. |
| `52322 + 0xBC` | Skip the aspect-dependent offset multipliers with an unconditional jump. |
| `RE::MainMenu::VTABLE[0]`, slots `0x02` and `0x05` | Reset fade state at `PostCreate` and signal the movie from `AdvanceMovie`. |
| `RE::MistMenu::VTABLE[0]`, slot `0x06` | Clear the window render target after normal startup drawing until the movie takes over. |

From an x64 Visual Studio 2022 developer prompt at the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target menu-camera
	cmake --install plugins/build/menu-camera --prefix plugins/dist
```

Do not run `plugins/build.cmd`. Serialize builds with `plugins/.build.lock`. With MO2 closed, install the staged DLL through:

```text
	python tools/upgrade/apply.py --only "Elder Souls Menu Camera (dev)"
```

Run `python -m unittest discover -s plugins/menu-camera/tests` to check both aspect branches against the local 1.6.1170 image. Verify the main menu and loading screens at 16:9, 16:10, 21:9, and 32:9. Compare vertical framing, logo placement, and clipping, then check that world and inventory cameras remain unchanged. Inspect `ElderSoulsMenuCamera.log` for refusal messages.

Build `menu-camera-readiness-test` and run `plugins/build/menu-camera/menu-camera-readiness-test.exe` for the fade-mode and deadline checks. The ENB SDK header and example are not vendored. The DLL uses original declarations for the required runtime ABI.
