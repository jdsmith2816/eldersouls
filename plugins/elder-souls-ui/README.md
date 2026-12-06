# Elder Souls UI native plugin

ElderSoulsUI.dll lets the HUD show your mount's stamina while riding and your remaining air underwater. It supplies live values to the larger Elder Souls UI package without changing those values.

## Origin

This is an Elder Souls presentation plugin, not a recreation. The mount-stamina hook adapts [Horse Stamina HUD by Parapets](https://github.com/Exit-9B/Horse-Stamina-HUD) under the MIT license. The full copyright and permission notice remains in [src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-ui/src/main.cpp).

The surrounding package rebuilds the list's HUD and menu presentation. Its artwork, script inputs, and credits are documented in the [UI builder reference](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/es-ui/README.md).

## Behavior

While you ride, the native stamina meter uses your mount's current stamina and effective maximum. On foot, the original meter function runs. The Scaleform feed also lets the patched HUD size the bar for the mount.

The breath feed returns your current breath timer and the engine's breath maximum while your head is underwater. The patched HUD shows a steel-blue bar only below full air. Waterbreathing keeps air full, so the bar stays hidden.

The complete UI package places the HUD inside a centered 16:9 content rectangle and adapts supported menus to the screen aspect. The DLL also expands the main-menu diorama horizontally beyond 16:9 and removes MistMenu's extra logo scale and offset factors. It leaves world, inventory, and map cameras alone. MistMenu loading-screen models share the corrected projection.

The startup cover clears MistMenu's render target to black until the movie accepts `_root.ESMenuPending()`. The movie fades in after `_root.ESMenuReady()`. No scene node or lighting setting changes. A main-menu `PostCreate` resets this state on return to the menu. Pre-load and new-game messages release the native cover before loading.

## Configuration

`Data/SKSE/Plugins/ElderSoulsUI.ini` has one section, `[MenuFade]`, with `Mode = auto|timed|off`. `auto` waits 250 milliseconds after both the first movie update and a compatible ENB's first EndFrame with render information. Without compatible ENB exports, it uses a 250-millisecond hold. `timed` always uses that fixed hold. `off` disables the cover and signals ready on the first movie update. Unknown values use `auto`. The movie has a bounded fallback when the DLL is missing.

The breath feed reads the winning game settings `fActorSwimBreathBase` and `fActorSwimBreathMult` at data load. Its maximum is `base + 50 * multiplier`. The DLL does not override those settings.

The shipped UI uses both native feeds. HUD positions, dimensions, fade rules, and build-time artwork parameters belong to the [UI builder reference](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/es-ui/README.md), not a native configuration file.

## Differences and fixes

There is no single original mod to reproduce. The DLL changes presentation only. The following registry entries cover the DLL and its surrounding UI package.

| Fix entry | Change |
|---|---|
| [es-ui-horse-stamina-breath](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Supply mount stamina and breath without changing gameplay values. |
| [es-ui-cur-canonical-layout](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Use the canonical layout, effective-maximum bar widths, and shared fade. |
| [pending-controlmap-creations-context](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Insert the missing native Creations Menu context without changing existing bindings. |
| [es-ui-lih-helper-art-and-retired-writers](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Remove helper rectangles and retired layout writers. |
| [es-ui-morehud-content-rectangle](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Place moreHUD panels in the content rectangle while retaining target overlays. |
| [es-ui-skyui-activeeffects-slot](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Fix active-effect placement and lock its layout controls. |
| [es-ui-skyui-widget-content-rectangle](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Give SkyUI widgets the same content offset and scale. |
| [es-ui-sqm-mcm-fade-toggle](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Disable SQM's independent fade and hide it in beast form. |
| [es-ui-widget-mod-retired-gold-writer](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Replace the retired gold writer with filtered inventory events. |
| [es-ui-startup-notification-filter](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Hold and log ordinary startup notifications until quiet time or the cap. |
| [es-ui-skyrim-souls-stealth-meter-variable](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Remove a stale movie variable so the live stealth meter resolves. |
| [es-ui-main-menu-diorama](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Use the approved 3D hall, vanilla-based menu, Hor+ camera, and ready-gated startup. |
| [dear-diary-aspect-aware-stats](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Adapt StatsMenu while retaining the Custom Skills label repair. |
| [race-menu-aspect-aware-current-assets](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Adapt current RaceMenu assets and panel anchors. |
| [ez2c-recreation-aspect-aware-layout](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Fit the dialogue menu into the content rectangle without changing input. |
| [es-ui-dodge-style-toggle-unbound](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Leave the dodge-style toggle unbound by default. |
| [es-ui-glenmoril-gimmick-key](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Set the gimmick default to H. Existing saves need an MCM rebind. |
| [es-ui-forgotten-magic-storm-gate-key](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) | Set Storm Gate's default to N. Existing saves need an MCM rebind. |

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. The DLL rejects other runtimes. An unexpected MistMenu FOV call or aspect instruction refuses installation before any menu patch is written.

Install the complete generated UI mod and its filtered MCM successor. The native feeds alone do not add the breath artwork or mount-dependent bar width. The package also needs its pinned UI inputs and Papyrus dependencies, including PapyrusUtil for the startup log. Keep the original main-menu music provider enabled.

Another plugin that replaces `ActorValueMeter::GetFillPct` conflicts with the mount hook. An unexpected slot disables that feature and logs the reason. Missing Address Library IDs disable the affected feed. Do not combine the native hook with Horse Stamina HUD. Movie replacements must preserve the UI package's patched HUD and menu callbacks.

## Maintainer reference

The complete native implementation is in [src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-ui/src/main.cpp). The package builder, movie patches, layout data, and player alias are under [tools/recreate/es-ui](https://github.com/jdsmith2816/eldersouls/tree/main/tools/recreate/es-ui).

| Address Library ID on 1.6.1170 | Use |
|---|---|
| `215374`, slot `5`, expected `51660` | Replace the meter fill-percentage virtual function. |
| `38702`, `38469` | Require the mount actor-value read paths before enabling the hook. |
| `39352` | Require the breath-timer read path before exposing breath. |
| `52310 + 0x99`, `52311 + 0x7F`, `52323 + 0xA2`, `52325 + 0x35` | Wrap MistMenu's calls to FOV setter `52742`. |
| `52322 + 0x3CA`, `52322 + 0xBC` | Remove wide-aspect logo scale and offset multipliers. |
| `MainMenu` slots `0x02`, `0x05`; `MistMenu` slot `0x06` | Reset readiness, signal the movie, and cover startup drawing. |

Installation runs at SKSE load. The `kDataLoaded` listener caches game-setting pointers. The fill hook and Scaleform getters read values synchronously in their HUD or movie callback. This DLL creates no worker and uses no SKSE AddTask queue.

`skse.plugins.ElderSoulsUI.MountStamina()` and `.Breath()` return `{current, maximum}` or `undefined` when unavailable. The mount maximum subtracts the damage modifier from the current actor value. Its percentage returns zero for a zero maximum.

From an x64 Visual Studio 2022 developer prompt at the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target elder-souls-ui
	cmake --install plugins/build/elder-souls-ui --prefix plugins/dist
```

Do not run `plugins/build.cmd`. Serialize builds with `plugins/.build.lock`. The scoped install stages `ElderSoulsUI/SKSE/Plugins/ElderSoulsUI.dll`. Then build the package with `python tools/recreate/es-ui/build.py --ffdec <ffdec.jar> --verify` after preparing its pinned inputs.

With MO2 closed, `python tools/upgrade/apply.py --only "Elder Souls - UI"` installs that manifest payload. This scoped command is not the complete UI migration. The filtered MCM successor, global disables, pins, and plugin states require the [release apply order](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/es-ui/README.md#release-apply-order).

Build and run `elder-souls-ui-readiness-test` for mode and deadline checks. `python -m unittest discover -s plugins/elder-souls-ui/tests` checks the menu patch bytes against the audited game image. Run `python -m unittest discover -s tools/recreate/es-ui -p "test_*.py"` for package tests. The builder's `--verify` checks generated movies. `runtime_rows.py --batch` exercises the HUD feeds. Check main-menu pages, startup, Continue, New Game, and loading screens at 16:9, 16:10, 21:9, and 32:9 with ENB on and off after a menu change.
