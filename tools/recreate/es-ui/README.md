# Elder Souls UI

## Data shape

The HUD owns one canonical element table in 1280 by 720 coordinates. Positions are the artwork bounds' top-left corner, not the original movie registration point. The compass uses its frame bounds, not the off-mask marker strip. The signet uses the bitmap's square bounds, including its transparent margin.

| Element | Anchor | X | Y | Width | Height |
|---|---|---:|---:|---:|---:|
| Sunlight emblem | Content top-left | 66 | 39 | 79.2 | 79.2 |
| Health | Content top-left | 137.2 | 59.75 | `barWidth(healthMax)` | 14.8 |
| Magicka | Content top-left | 137.2 | 72.3 | `barWidth(magickaMax)` | 14.25 |
| Stamina | Content top-left | 137.2 | 83.3 | `barWidth(staminaMax)`, or `barWidth(mountStaminaMax)` while mounted | 15.15 |
| Compass and shout meter | Content top-left | 141.265 | 31.97 | 254.555 | 25.2 |
| Breath | Content top-left | 137.2 | 94.3 | 226.105 | 14.25 |

`layout.json` holds the breath entry. Its width is `barWidth(300)`: air has no actor-value maximum to scale by, so the bar keeps one short, fixed length. Its Y repeats the 11-unit step from magicka to stamina.

The remaining native clips use registration-point anchors. Their sizes are percentages of their authored sizes, so dynamic text and timeline animation keep their original dimensions. Both axes use the listed size. "Unchanged" means the base preset does not assign an alpha; the original HUD code retains that control.

| Native clip | X | Y | Size | Base alpha |
|---|---:|---:|---:|---:|
| `SubtitleTextHolder` | 640.15 | 604 | 80% | 100 |
| `ArrowInfoInstance` | 1267.5 | 667.5 | 80% | 100 |
| `BottomLeftLockInstance` | 22.5 | 737.5 | 80% | 100 |
| `BottomRightLockInstance` | 1257.5 | 737.5 | 80% | 100 |
| `EnemyHealth_mc` | 381.95 | 667.95 | 125% | Unchanged |
| `StealthMeterInstance` | 639.9 | 649.85 | 38% | Unchanged |
| `Crosshair` | 639.85 | 360.15 | 21% | Unchanged |
| `SneakCrosshair` | 639.95 | 360.1 | 21% | Unchanged |
| `MessagesBlock` | 66 | 150 | 100% | Unchanged |
| `LocationLockBase` | 1277.5 | 22.5 | 80% | Unchanged |
| `ActivateButton_tf` | Callback-owned | Callback-owned | 0% | Unchanged |
| `RolloverNameInstance` | 129.7 | 433.6 | 80% | Unchanged |
| `GrayBarInstance` | 534.05 | 485.65 | 80% | Unchanged |
| `RolloverInfoInstance` | 377.65 | 489.65 | 80% | Unchanged |
| `FavorBackButtonBase` | 1277.5 | 727.5 | 80% | Unchanged |
| `QuestUpdateBaseInstance.LevelMeterBaseInstance` | 616.4 | 208.5 | 85% | Unchanged |
| `QuestUpdateBaseInstance.ObjectiveLineInstance` | 642.4 | 194.15 | 80% | Unchanged |
| `QuestUpdateBaseInstance.ShoutAnimatedLetter` | 532.7 | 190.5 | 80% | Unchanged |
| `QuestUpdateBaseInstance.AnimatedLetter_mc` | 665.4 | 126.7 | 80% | Unchanged |

The build derives these entries and the HUD's hidden configuration clips from the hash-pinned base 16:9 XML and `ApplyHUD`/`LoadDummy` menu scripts. It also preserves the base marker, crosshair, sneak-meter, and alternate-health-art flags. The HUD editor is not enabled. These native clips do not join the seven-member shared fade group.

`SetCrosshairTarget` owns the activate-button text field's position. The base preset disables its icon through zero scale and `ActButton._visible=false`. Its dynamic X and GFx's two-unit text-field gutter are not static layout coordinates. The visible target name and item information retain their content-relative anchors.

## Widgets and additional HUD owners

The base 1.5.3 MCM preset, widget initialization scripts, and moreHUD JSON supply these anchors. Widget anchors are registration points, not artwork bounds. Every SkyUI widget shares the patched loader's 1280 by 720 coordinate space. The container itself supplies the content offset and scale, so a widget's child icons, text, queues, and hit areas move together.

| Element | Anchor | X | Y | Size and state |
|---|---|---:|---:|---|
| Souls Quick Menu | Left/top registration | 125 | 425 | 80%; shared health visibility and fade; hidden in beast form |
| SQM left-hand icon | Child registration | 75 | 523 | 80% of authored size |
| SQM right-hand icon | Child registration | 247 | 523 | 80% of authored size |
| SQM shout icon | Child registration | 153 | 469 | 80% of authored size |
| SQM potion icon | Child registration | 167 | 595 | 80% of authored size |
| SQM flask counter | Text-field registration | 195 | 634 | 80% of authored size; dynamic text |
| SQM up name | Text-field registration | 139 | 405 | 80% of authored size |
| SQM left name | Text-field registration | -99 | 469 | Authored right-aligned text field; visible text is inside its field |
| SQM right name | Text-field registration | 225 | 469 | 80% of authored size |
| SQM down name | Text-field registration | 139 | 657 | 80% of authored size |
| SQM queue slots and decorative slot art | Children of the SQM registration point | `125 + 0.8 * authoredX` | `425 + 0.8 * authoredY` | Preserve authored queue animations and icon selection |
| SkyUI active effects | Left/top registration | 66 | 234 | 32-unit icons, six per horizontal group; dynamic effect count |
| Gold counter | Left/bottom registration | 1070 | 640 | 125%; shared health visibility and fade |
| moreHUD bottom panel | Percentage registration | 616.42 | `720 - panelHeight` | 100%; X is `(1280 - 651) * 0.98` |
| moreHUD inventory count panel | Percentage registration | 17.98 | `720 - panelHeight` | 100%; X is `(1280 - 381) * 0.02` |
| moreHUD side panel | Percentage registration | `(1280 - holderWidth) * 0.82` | `(720 - holderHeight) * 0.66` | 100%; the holder tracks the current target's content |
| Any other SkyUI widget | Its configured horizontal and vertical anchors | Configured X in 0..1280 | Configured Y in 0..720 | Its configured size; automatically uses the same loader |
| Native tutorial hints and art | Authored registration | 71.7 | 655.45 | 100%; child timeline controls appearance |
| Native left/right weapon charges | `BottomLeftLockInstance` and `BottomRightLockInstance` above | Parent-owned | Parent-owned | Preserve each child timeline and charge callback |
| Native location name | `LocationLockBase` above | Parent-owned | Parent-owned | Preserve child animation |
| Native quest, objective, level and shout notifications | `QuestUpdateBaseInstance` children above | Parent-owned | Parent-owned | Preserve child animation |
| moreHUD enemy level, soul, magicka, stamina and stat information | Native enemy-health anchor above | Parent-owned | Parent-owned | Stack health, magicka and stamina at 11.5 units before parent scaling; zero per-meter offsets; preserve target-dependent dimensions |
| Floating quest markers and Floating Healthbars | Engine-projected target | Projected | Projected | World targets, not screen-edge anchors; retain the target projection |
| moreHUD Inventory Edition | Inventory-menu item card | Menu-owned | Menu-owned | Not a HUD panel; its menu owns its layout |
| Atlas compass markers | Native compass child | Parent-owned | Parent-owned | Marker artwork and display distance do not move the compass frame |
| SmoothCam world crosshair and prediction arc | Engine-projected aim target | Projected | Projected | Preserve the world-space aim point |
| GIST notifications | Native `MessagesBlock` above | Parent-owned | Parent-owned | Native message presentation |
| Dodge MCM stealth-meter visibility | Native `StealthMeterInstance` | 639.9 | 649.85 | The dodge setting controls alpha, not position |
| Native `WidgetOverlay` movie | Empty at startup | None | None | Creates no visible overlay by itself; a caller that creates one needs a layout entry |
| LIH `fadeInfo_mc`, `fadeItem_mc`, and helper `AltCrosshair` | Non-drawing timeline controls | None | None | Their three off-canvas authoring rectangles are removed; callbacks and timeline actions remain |

The negative SQM name-field registration and native off-frame lock registrations are authored text and animation bounds. They are not new screen-edge anchors.

Text-field anchors are authored positions. The verifier accounts for GFx's built-in padding and the field's own scale before comparing them with the table.

Widget Mod is retired. The HUD imports only the gold symbol and its dependencies from the pinned CUIR gold movie. It has no Widget Mod quest, polling manager, or MCM. The existing player alias filters inventory events to `Gold001`. Item-added and item-removed events push the actual inventory count. Initialization, save load, and HUD creation also push the count. The existing maximum-stat comparison does not poll gold.

Notification option A is the confirmed layout. `layout.json` contains its single canonical entry at X=66, Y=150, with width 360, height 60, 20-unit lines, and a three-line limit. The signet ends at Y=118.2, so the gap is 31.8 units. Long messages shrink to one bounded line. The independent active-effects slot starts at X=66, Y=234, 24 units below the notification box.

moreHUD keeps its original parent and native enemy overlays. Only its bottom, inventory, and side panel transforms use the content rectangle. Their configured percentages and scales remain unchanged. No patch assigns to global `Stage` properties.

## Membership

The signet, compass, three bars, gold, and Souls Quick Menu use Health's mode membership and one 0.4-second fade clock. With the native feed, stamina also belongs to `HorseMode`; without it, the original stamina-only `HorseMode` exception remains. The breath bar is the one conditional member: it shows only while the group is shown and the native feed reports the player's head underwater with air below full. SQM has one additional exception. It fades out in werewolf, werebear, and vampire lord form, and returns over 0.4 seconds after reversion. Race-switch events on the player alias supply this state. Manbeast overrides the vanilla werewolf race and Scion adds no race records, so the three vanilla beast race identities cover the installed overhauls.

The SQM opacity slider multiplies its holder's shared alpha. Its independent fade-out option stays off and disabled in the patched MCM. Active effects, moreHUD, and projected target overlays keep their original show/hide rules.


For a visible rectangle `(x, y, W, H)`, the movie computes:

```text
contentW = min(W, H * 16 / 9)
contentH = min(H, W * 9 / 16)
contentX = x + (W - contentW) / 2
contentY = y + (H - contentH) / 2
scale = contentW / 1280
screenX = contentX + canonicalX * scale
screenY = contentY + canonicalY * scale
```

The movie converts those global points into each element's parent coordinates. It does not change `Stage.visibleRect`, `Stage.safeRect`, or the game's viewport. The table is reapplied after the original HUD's position writers.

The effective maximum is `Actor.GetActorValueMax`, including equipment and active effects. The width model is:

```text
fillWidth(maximum) = 640 * clamp(maximum, 0, 950) / 950
barWidth(maximum) = 24 + fillWidth(maximum)
```

The frame uses the original 425 by 28 bitmap, split into one left end, one centre, and one right end. Both 12-unit ends keep their width. The centre, background, original percentage-controlled fill, and flash share the same inner span. The old nested frame placements and the outer scaling grids are removed. All three bars start at X=137.2, so equal maxima have equal right endpoints. The 950 display calibration is `150 + 10 * (81 - 1)`. It is not an actor-value or level cap. Values above 950 keep a 640-unit centre and a 664-unit total width.

| Effective maximum | Centre width | Total width |
|---:|---:|---:|
| 100 | 67.368 | 91.368 |
| 150 | 101.053 | 125.053 |
| 300 | 202.105 | 226.105 |
| 600 | 404.211 | 428.211 |
| 950 and above | 640 | 664 |

The longest right edge is 801.2, inside the 1280-unit content width. The compass ends at Y=57.17, above health's Y=59.75. The width budget does not collide with the compass.

One shared clock interpolates alpha over 0.4 seconds from Health's existing `ShowElements` result. Magicka has the same membership. The clips remain drawable until alpha reaches zero. This changes the compass's membership in exactly two modes: `Favor` and `DialogueMode`. The original compass was present and the player bars were absent in those modes. The whole group now follows health. No new show/hide trigger is added.

In `HorseMode` the original movie hides player stamina and has no horse-stamina clip or callback. With the native feed the HUD adds `HorseMode` to stamina's membership the first time it sees the feed, so stamina stays drawn while riding and shows the mount (see "Mount stamina and breath"). Without the feed, stamina remains the sole per-element exception in `HorseMode`: hidden while health, magicka, the compass, and the emblem remain present, with the same transition start and 0.4-second interpolation as the group. `WarHorseMode` retains the original membership, with stamina present.

## Mount stamina and breath

`plugins/elder-souls-ui` builds `ElderSoulsUI.dll`, which the UI mod installs. Both features need native code: Papyrus cannot read a mount's stamina every frame, and nothing in Papyrus exposes the engine's breath timer.

- **Mount stamina.** The engine fills the HUD stamina meter through `ActorValueMeter::GetFillPct` (AE 51660, vtable slot 5). The DLL replaces that slot, as Horse Stamina HUD by Parapets does (MIT; notice in `main.cpp`). While the player is on a mount, it returns the engine's own percent formula applied to the mount: `max(stamina, 0) / (stamina - damage modifier)`. The engine's fill animation, force updates and stamina fade callbacks keep working unchanged. The Scaleform function `skse.plugins.ElderSoulsUI.MountStamina()` returns `{current, maximum}` for the mount, or `undefined` on foot. The HUD sizes stamina from that maximum on the same `barWidth` scale. When the source changes, the width moves from the old size to the new one over 0.4 s; alpha does not change.
- **Breath.** `skse.plugins.ElderSoulsUI.Breath()` returns `{current, maximum}` while the player's `kUnderwater` flag is set, otherwise `undefined`. `current` is the process's breath timer (`AIProcess::GetBreathTimer`, AE 39352). `maximum` is `fActorSwimBreathBase + 50 * fActorSwimBreathMult`, the pool the engine's swim update (AE 37348) and full-breath test (AE 37213) use. The engine drains the timer only while the head is underwater without Waterbreathing, and sets it back to the maximum at once otherwise. The bar fills from the left at `current / maximum` through a scaled mask. Its fill is the stamina bitmap recoloured at build time to a pale steel blue (`BREATH_TINT` in `build.py`), inside the same frame and fixed 12-unit ends.
- **Waterbreathing.** The bar stays hidden. Under Waterbreathing the engine keeps air at its maximum, so the shared rule (underwater and below full) already hides it; a full bar would only say that nothing is happening.

Each feature fails closed. The DLL loads only on 1.6.1170 or later. It looks every Address Library ID up without CommonLib's fatal path and checks that the vtable slot still holds the original function before writing it. A missing ID or an unexpected slot leaves that Scaleform function unregistered and logs the reason to `ElderSoulsUI.log`. The HUD then keeps the original `HorseMode` membership, and no breath bar appears.

The signet is Customizable UI Replacer's static Dark Souls sunlight emblem. Its `AstrolabeTexturedSymbol` export has only one unnamed art placement. It has no hour, centre, or month clips. The build copies that symbol's art dependencies without changing them. There is no time feed or clock code.

## Build

Run from the repository root:

```text
flock plugins/.build.lock plugins/build.cmd --target elder-souls-ui
python tools/recreate/es-ui/build.py --ffdec <ffdec.jar> --verify
```

The build rejects changed input movies before exporting scripts. It applies the checked-in patches and HUD methods. FFDec and temporary exported scripts stay outside the repository. Generated movies, compiled scripts, the light-flagged plugin, `SKSE/Plugins/ElderSoulsUI.dll` copied from `plugins/dist`, and the build audit go to `dist`. The build stops if the DLL has not been built.

The patch anchors and XML artwork builder require FFDec 20.1.0. The builder checks SHA-256 pins for both `ffdec.jar` and `lib/ffdec_lib.jar` before changing its output. The build audit records those pins, the Papyrus compiler hash and every imported Papyrus source hash. Newer FFDec exports change variable names and matrix serialization; rebase and verify the patches before changing the tool pins.

The HUD art inputs are from Customizable UI Replacer. WidgetLoader comes from SkyUI's BSA, and moreHUD's movie comes from its BSA. Each extracted member has a pinned SHA-256. Both moreHUD load paths receive identical patched bytes. The repository contains no complete third-party movie or art. Wabbajack must distribute generated movies as patches against their original downloads.

Papyrus output has canonical string-table and dictionary order. Compiler/user metadata and debug timestamps are normalized. Instruction order, parameter order, opcodes, values, and debug line mappings are preserved. This removes the stock assembler's nondeterministic dictionary serialization from rebuild comparisons.

The plugin contains only a start-game-enabled presentation quest and its forced player alias. It changes no stats, perks, or game settings. The alias sends the three maxima after initialization, on save load, on HUD creation, and when a half-second comparison detects a change.

## Development scope

Development installation changes only `Dev - Classic`. `Elder Souls - UI` wins the HUD, loader and menu movies. `Elder Souls - MCM Configuration (Elder Souls - UI)` supplies the filtered MCM files, cleaned preset and patched SQM and SkyUI menus. The original MCM folder stays byte-intact. The release migration in `tools/upgrade/manifest.toml` is applied to the Classic instance by `tools/upgrade/apply.py`.

The MCM successor also moves GLENMORIL's Reiterpallasch gimmick to H and Forgotten Magic Redone's Storm Gate to N. Souls Quick Menu stays on G. The build patches the hash-pinned menu scripts and GLENMORIL's global in the cleaned preset; GLENMORIL's reset-to-default option also uses H. Existing saves retain serialized MCM values and changed globals. Rebind both keys through their MCMs when updating an existing save.

`audit_keys.py --output <report.json>` exports the enabled release profile's control maps, compiled script defaults and key instructions, INI and JSON settings, FISS presets, and key globals. It includes active BSA members and records the winning input hashes. `python -m unittest discover -s tools/recreate/es-ui -p "test_*.py"` checks the built defaults and verifies that no other script behavior changed. `audit_hud.py --staged --profile "1. Elder Souls" --output <report.json>` checks the built UI and MCM payloads against the real profile without installing them.

## Measurement

With the development game loaded at the requested resolution, run:

```text
python tools/recreate/es-ui/verify_game.py --resolution 3840x2160 --output .scratch/ui/es-ui-step1/16x9 --maximum 300 --label max-300
```

The check changes actor values only in that test session. It waits for the Papyrus feed, reads the real clips' global bounds through `GetESUIMetrics`, and compares their pixel positions and widths with the content rectangle. It also captures the actual rendered frame and rejects a mismatched render resolution. The JSON report records every offset. Native capture's fidelity warning concerns golden-image comparisons, not the clip-bound measurements.

The build pins the base MCM preset plugin. It removes 173 Less Intrusive HUD globals, Widget Mod's override quest, and both retired masters. It rejects retained links to either mod and checks every retained record for typed equality after serialization. The original preset has no A Matter of Time master.

`verify_game.py` also checks every available native preset clip's registration point and scale. Timeline-only quest clips report their availability rather than fabricating bounds while absent.

The verifier records failed native checks before returning a nonzero exit code. It separately checks the frame ends, original fill, and frame background within one pixel. It checks equal right endpoints for equal maxima. Historical failed measurements are not overwritten by a passing summary.

Add `--prompt` only with the `ClassicSmoke` QASmoke fixture. It moves the test character to face the Dragonborn ammunition container, waits for the real target callback, and records the visible target-name and item-information bounds with a screenshot crop. It preserves the base preset's disabled key icon.

`python tools/recreate/es-ui/verify_fade.py --output .scratch/ui/es-ui-step2/fade` records the seven real group alphas in one UI task per sample while opening and closing the engine's TweenMenu. Add `--capture` for a native frame requested during the transition. Native screenshot writes can stall the renderer, so use the run without capture for the timing interval.

## Whole-composition measurement

```text
python tools/recreate/es-ui/verify_composition.py --resolution 3840x2160 --output .scratch/ui/es-ui-step2/3840x2160
python tools/recreate/es-ui/audit_hud.py --output .scratch/ui/es-ui-step2/hud-audit.json
```

The composition check runs the native check, measures every loaded SkyUI widget, checks SQM's icon and counter registration points, and measures all three moreHUD panels and gold. It checks the actual full-screen render dimensions and records every offset. Hidden panels are reported as hidden, not presented as rendered evidence.

The HUD audit reads the selected profile's enabled mods, plugins, and archive order. Loose files take precedence over archives. It lists the winning HUD movies, SkyUI widget scripts and quests, and HUD FISS and MCM presets. An unknown owner or a missing patched winner returns a nonzero exit code.

## Integrating a new HUD mod

1. Run `audit_hud.py --profile <profile> --output <report.json>` and identify the winning movie, script, quest, and preset.
2. Find the code that assigns the element's position. Check whether it uses SkyUI widget metrics, `Stage.visibleRect`, an MCM or FISS writer, a native callback, or a projected world target.
3. Add its anchor, dimensions, scale, and visibility owner to the canonical table. A SkyUI widget that uses the loader's metrics already uses the content rectangle. Check for independent stage-based placement inside its own movie.
4. Patch other placement owners locally. Do not change global `Stage` values. Pin the original movie or BSA-member hash and keep only the builder and patches in the repository.
5. Rebuild twice and compare output hashes. Extend the coverage audit with the specific owner and its table entry. Do not add a broad exemption for the new mod.
6. Verify the real clips and visible artwork at 3840x2160, 2560x1600, 5040x2160, and 7680x2160. Keep each position within two pixels of the table. Capture the entire frame and exercise mouse and controller input.

## Startup notifications

The HUD filters ordinary `ShowMessage` notifications after a new game or load. It keeps "Elder Souls initialization in progress... please wait" visible until three seconds pass without a held notification, with a sixty-second limit after loading ends. The progress text occupies the bottom of the three notification rows, and the queue shows at most two messages above it. At completion, the HUD removes the progress text and queues "Elder Souls initialization complete" through the normal notification animation.

Messages starting with the exact prefix `Elder Souls - ` pass immediately and do not extend the quiet period. Message boxes use a separate menu and are not intercepted. After initialization, the original notification queue receives messages normally.

The HUD buffers held messages until the player alias has registered its SKSE mod-event receiver. The alias uses PapyrusUtil 4.6's `MiscUtil.WriteToFile` to write `Data/SKSE/Plugins/ElderSoulsUI-startup-notifications.log`, relative to the game folder. PapyrusUtil 4.6 ignores the function's `timestamp` argument, so each line starts with the time the HUD held the message, as `[<ms> ms]` after loading ended (negative while loading). The alias truncates that file at each new-game or load startup, then appends each held message. Under MO2, a newly created file normally appears in overwrite. A failed write produces an allow-listed failure notification. `Debug.Trace` is a secondary path when Papyrus logging is already enabled, as in the dev profile. Release logging and tracing stay off; the migration changes neither setting. Held messages are not replayed on screen.

The notification format patch writes only the message's text field. The `TextFieldClip` that holds it is placed by the `MessageText` timeline, which fades it in and out through colour-transform keyframes; a script write to that clip's position or scale stops the timeline from moving it and leaves the message at alpha 0.

The movie begins a startup phase when it is created, in the loading state, so its clock does not run during the launch, the main menu or the first load. The player alias ends the loading state once the game is loaded, which starts the 3-second quiet period. A phase that ran during the first load used to finish before the alias armed a second one, so "Elder Souls initialization complete" appeared twice.

`verify_startup.py --ffdec <ffdec.jar> --output <report.json>` executes the method bodies exported from the built movie with an offline clock and GFx fixture. It checks quiet time, the cap, the allow-list, logger buffering, loading and reload behavior, row reservation, and the visible alpha of queued notifications against the built `MessageText` timeline. It also checks that a stale `StealthMeterInstance` variable cannot hide the live stealth meter (see the Skyrim Souls RE entry in `tools/upgrade/fixes.toml`). It then runs the whole HUD from `InitESUI` through its frame controller, the vanilla `SetModes` and the patched `ShowElements`, with a stand-in for the native feed: one completion notice on the first load after launch, stamina sized from the mount and back over 0.4 s without fading, the original `HorseMode` exception without the feed, and the breath bar's membership, fade and fill. It does not certify real SKSE event delivery, font rendering, or the native feed's values.

## In-game rows

`python tools/recreate/es-ui/runtime_rows.py --batch` runs the scripted rows in `Dev - Classic`: one startup phase on the first load after launch, the sixty-second startup cap with the allow-list and log times, notifications after startup, the stealth meter after menus and a beast-form reload, horse stamina (mount, sprint to drain the horse, dismount), a stolen horse and a mount with its AI disabled, the breath bar (dive, surface, Waterbreathing), composition at 1280x720, a return to the main menu, and composition at 1920x540, 1680x720 and 1280x800. It launches once per resolution through `tools/dev/lane.py`, changes the dev window only while MO2 is closed, restores 1280x720, and closes the game. Each row runs in its own process with bounded waits; a failure leaves a bundle (screenshot, state, log excerpts, crash logs) under `.scratch/ui/es-ui-fixes/runtime/failures`. `--check` reports missing saves or build output offline; a single row name runs that row against the running game.

## Main menu and aspect-aware menus

The splash builder patches the pinned Dear Diary `startmenu.swf`. It imports the list's existing illustration, keeps its proportions inside a centred 16:9 area, and covers the rest of the stage with black and soft side fades. Before that movie appears, three derived logo meshes use a generated transparent texture, so the scene stays black beneath ENB's unchanged startup text. The builder changes only the pinned source mesh's texture path, preserving its geometry and alpha property. Empty roots and fully culled shapes crash the 1.6.1170 main menu. Keep `Elder Souls - Main Menu Replacer` enabled because it supplies the unchanged music. See [the splash findings](splash/findings.md) for the input pins, verification and ENB 0.499 investigation. No documented ENB 0.499 banner-hide setting was found, and no speculative setting or binary patch is applied.

The menu builder patches the pinned Dear Diary StatsMenu, current RaceMenu BSA members, and the list's recreated EZ2C dialogue menu. StatsMenu composes `tools/recreate/csf-ui/StatsMenu.patch`, so the Custom Skills label fix remains in the final winning movie. Dear Diary's installed 21x9 overlay contains only StatsMenu. Its Wood and Paper assets remain enabled. RaceMenu uses its current parts and editor handling, not the old 2560 by 720 overlay. Dialogue retains the recreated callback bridge and installed ES Config.

`--verify` checks the compiled menus at 3840x2160, 2560x1600, 5040x2160 and 7680x2160. It verifies unchanged non-script artwork and timelines, repeated import hashes, and exported layout methods. The splash check also renders a full frame and compares its pixels with the intended bitmap. These are offline checks. [The menu acceptance rows](menus/acceptance.json) still require real input and rendering in the later game run.

## Release apply order

Rerun these steps after changing any UI input. Do not change a lane another agent is running. Apply only after MO2 and Skyrim in that lane have closed.

1. Keep the original `Elder Souls - MCM Configuration` folder unchanged. The builder hash-checks and reads that original even after migration. It cleans `dist` before each build, so stale outputs cannot ship.
2. Build the existing dialogue recreation and Custom Skills label output with `python tools/recreate/ezmenu/build.py --ffdec <ffdec.jar>` and `python tools/recreate/csf-ui/build.py --ffdec <ffdec.jar>`.
3. Build and verify the final UI with `python tools/recreate/es-ui/build.py --ffdec <ffdec.jar> --verify`. Its `dist/mcm` successor excludes the LIH and Widget Mod writers and original preset, then receives the cleaned preset and patched MCM scripts. SkyUI's fixed-layout active-effects controls are disabled; its enabled toggle and minimum duration remain usable.
4. Run `python tools/recreate/es-ui/verify_release.py --output <report.json>`. It selects both real manifest payloads and migrates temporary profile copies only. It checks UI priority, plugin states, repeat application, unchanged original MCM files and unchanged Papyrus settings.
5. Preview the complete Classic manifest with `python tools/upgrade/apply.py --dry-run`, then apply it with `python tools/upgrade/apply.py`. Build the other declared local outputs first, as required by their own instructions. `--only` skips global disables and pins, so it is not the complete release migration command.
6. The applier installs the filtered MCM successor before UI, disables the original MCM only in `1. Elder Souls` and `Dev - Classic`, and disables their retired HUD mods and fixed-aspect overlays. It enables the presentation quest and cleaned preset in those same profiles. Existing plugins keep their order; a missing UI plugin is inserted after the cleaned preset. The comparison and editor profiles retain their original mods and plugin states. No files are removed from the shared original MCM folder.
7. Run `audit_hud.py` against the migrated release and development profiles, then perform the consolidated in-game rows. Keep Widescreen Scale Removed and the original main-menu music provider enabled. Preserve `controlmap_custom.txt`. Wabbajack must match the successor's unchanged files to the original archive bytes rather than inline them. Distribute third-party-derived SWFs as patches against their original downloads. Exclude the generated startup notification log from release artifacts.

## Controller map compatibility

The 1.5.3 control map has 17 contexts. Skyrim 1.6.1170 adds the Creations Menu context before Favor. The builder pins the list's original map and the native BSA member. It inserts only the missing context, checks that all 17 original contexts retain every binding, and rejects output without CRLF line endings. The UI mod must win `interface/controls/pc/controlmap.txt` over Elder Souls - Controlmap and The Ultimate Dodge Mod.

The build does not delete, rename, or rewrite `controlmap_custom.txt`. Preserve an existing remap file when updating the list. The development profile's gamepad-enable setting is restored after the input checks.
