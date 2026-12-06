# Menu camera prototype

This dev-only plugin expands the main-menu diorama horizontally on wide screens. It is not part of the shipped UI.

## Origin

This is an Elder Souls prototype for the Vista and Bonfire diorama profiles, not a recreation of another mod. The [manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml#L267) limits its installation to those profiles.

## Behavior

At 16:9 and narrower aspects, the projection stays unchanged. On wider screens, the plugin preserves the current FOV's 16:9 vertical extent and expands its horizontal extent. Near and far planes stay unchanged.

It removes MistMenu's extra wide-aspect model scale and position-offset multipliers. The logo retains its 16:9 scale and placement instead of shrinking and moving.

Loading screens also use MistMenu and receive these changes. The list's illustration planes were captured unclipped at 32:9. Expansion of vanilla 3D loading models is inferred from the hook scope, not a captured example. Inventory, map, and world cameras are outside these hooks.

## Configuration

The DLL reads no configuration file and has no settings. The 16:9 reference aspect is compiled into the source.

## Differences and fixes

There is no original mod to match and no registered fix for this prototype. Its loading-screen changes remain dev-only.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. The DLL rejects other runtimes. A changed FOV call or aspect instruction refuses installation before any patch is written.

Other plugins that replace the same MistMenu calls or instructions conflict. The release compiler excludes this mod and rejects a release profile that enables it. See [dev profile setup](https://github.com/jdsmith2816/eldersouls/blob/main/docs/agents/dev-profiles.md#menu-camera).

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/menu-camera/src/main.cpp) contains the complete DLL. Installation runs at SKSE load. The callbacks execute inline on MistMenu's UI camera path, not through an SKSE task or a worker created by this plugin.

| Address Library site on 1.6.1170 | Patch |
|---|---|
| `52310 + 0x99`, `52311 + 0x7F`, `52323 + 0xA2`, `52325 + 0x35` | Wrap calls to FOV setter `52742` for thumbstick, mouse, setup, and adjustment. |
| `52322 + 0x3CA` | Replace `mulss xmm6, xmm7` with four NOPs. |
| `52322 + 0xBC` | Skip the aspect-dependent offset multipliers with an unconditional jump. |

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
