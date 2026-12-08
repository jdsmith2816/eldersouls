# Elder Souls - UI

Elder Souls - UI provides the main menu, HUD, and wide-screen menu layout. It changes presentation without changing gameplay values.

## Credits

The mount-stamina hook adapts [Horse Stamina HUD by Parapets](https://github.com/Exit-9B/Horse-Stamina-HUD), under the MIT license.

## Behavior

The main menu uses a 3D Nordic hall, a vanilla-based start menu, and a black startup cover until the scene is ready.

The HUD stays inside a centered 16:9 area. Bars scale with their effective maximum values. Active effects form a compact row beneath the stat bars, with notifications below them. Supported menus adapt to wide screens.

While you ride, the native stamina meter uses your mount's current stamina and effective maximum. On foot, the original meter function runs. The Scaleform feed also lets the patched HUD size the bar for the mount.

The breath feed returns your current breath timer and the engine's breath maximum while your head is underwater. The patched HUD shows a steel-blue bar only below full air. Waterbreathing keeps air full, so the bar stays hidden.

The complete UI package places the HUD inside a centered 16:9 content rectangle and adapts supported menus to the screen aspect. The DLL also expands the main-menu diorama horizontally beyond 16:9 and removes MistMenu's extra logo scale and offset factors. It leaves world, inventory, and map cameras alone. MistMenu loading-screen models share the corrected projection.

The startup cover clears MistMenu's render target to black until the movie accepts `_root.ESMenuPending()`. The movie fades in after `_root.ESMenuReady()`. No scene node or lighting setting changes. A main-menu `PostCreate` resets this state on return to the menu. Pre-load and new-game messages release the native cover before loading.

The diorama sounds Alduin's shout. The scene's 30-second loop holds one shout, and the DLL plays the vanilla word Yol as he rears back, Toor Shul as he thrusts forward and opens his jaws, and the dragon-fire loop while the breath burns. Each sound starts at its second of the loop, read from the scene's own animation clock, so the sound stays with the picture at any frame rate. When the menu fades in, the DLL moves the loop to its 13th second, so the shout comes about seven seconds after the menu appears in every launch. Loading a game, starting a new one, or leaving the main menu any other way fades the sounds out.

The DLL fixes a vanilla Scaleform renderer overflow that affects every super-ultrawide player, not just the diorama. At 32:9, native movie backdrops can reverse because their stage coordinates exceed signed 16-bit twips. The hook draws the existing backdrop with a float transform and small vertices. Its color, opacity, viewport, and timing stay unchanged. Movies whose bounds fit keep the original drawing path.

## Configuration

`Data/SKSE/Plugins/ElderSoulsUI.ini` has two sections. `[MenuFade]` has `Mode = auto|timed|off`. `auto` waits 250 milliseconds after both the first movie update and a compatible ENB's first EndFrame with render information. Without compatible ENB exports, it uses a 250-millisecond hold. `timed` always uses that fixed hold. `off` disables the cover and signals ready on the first movie update. Unknown values use `auto`. The movie has a bounded fallback when the DLL is missing.

`[MenuStory]` has `Sound = true|false`, and the default is `true`. `false` silences the shout and the fire. The menu music still plays, and the loop still moves when the menu appears.

The breath feed reads the winning game settings `fActorSwimBreathBase` and `fActorSwimBreathMult` at data load. Its maximum is `base + 50 * multiplier`. The DLL does not override those settings.

The shipped UI uses both native feeds. HUD positions and dimensions are set by the UI package, not a native configuration file.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. The DLL rejects other runtimes. An unexpected MistMenu FOV call or aspect instruction refuses installation before any menu patch is written.

Install the complete UI mod and its matching MCM configuration. The native feeds alone do not add the breath artwork or mount-dependent bar width. PapyrusUtil is required for the startup log. Keep the original main-menu music provider enabled.

Another plugin that replaces `ActorValueMeter::GetFillPct` conflicts with the mount hook. An unexpected slot disables that feature and logs the reason. Missing Address Library IDs disable the affected feed. Do not combine the native hook with Horse Stamina HUD. Movie replacements must preserve the UI package's patched HUD and menu callbacks.

The backdrop hook checks the native `BeginDisplay` slot and its background-color call before installation. Another plugin that replaces that slot disables this fix and logs the conflict.

The shout's sounds need the Elder Souls diorama. A replacement main-menu scene without a 30-second bone loop stays silent and keeps its own timing, and the log says so. A frame that stalls for more than a second skips any word it passes, while the fire sound still follows the picture.


Native release archives include `SOURCE.zip`, their license, and dependency notices. Download the matching archive and the linked CommonLibSSE-NG source archive from [public releases](https://github.com/jdsmith2816/eldersouls/releases). The working development repository is private.
