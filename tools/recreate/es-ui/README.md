# Elder Souls UI HUD core

## Data shape

The HUD owns one canonical element table in 1280 by 720 coordinates. Positions are the artwork bounds' top-left corner, not the original movie registration point. The compass uses its frame bounds, not the off-mask marker strip. The signet uses the bitmap's square bounds, including its transparent margin.

| Element | Anchor | X | Y | Width | Height |
|---|---|---:|---:|---:|---:|
| Sunlight emblem | Content top-left | 66 | 39 | 79.2 | 79.2 |
| Health | Content top-left | 137.2 | 59.75 | `barWidth(healthMax)` | 14.8 |
| Magicka | Content top-left | 137.2 | 72.3 | `barWidth(magickaMax)` | 14.25 |
| Stamina | Content top-left | 137.2 | 83.3 | `barWidth(staminaMax)` | 15.15 |
| Compass and shout meter | Content top-left | 141.265 | 31.97 | 254.555 | 25.2 |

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
| `MessagesBlock` | 2.5 | 112.5 | 70% | Unchanged |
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

The build derives these entries and the HUD's hidden configuration clips from the hash-pinned base 16:9 XML and `ApplyHUD`/`LoadDummy` menu scripts. It also preserves the base marker, crosshair, sneak-meter, and alternate-health-art flags. The HUD editor is not enabled. These native clips do not join the five-element fade group.

`SetCrosshairTarget` owns the activate-button text field's position. The base preset disables its icon through zero scale and `ActButton._visible=false`. Its dynamic X and GFx's two-unit text-field gutter are not static layout coordinates. The visible target name and item information retain their content-relative anchors.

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

Stamina is the sole per-element exception in `HorseMode`. The original movie hides player stamina there and has no separate horse-stamina clip or callback. It remains hidden while health, magicka, the compass, and the emblem remain present. Its alpha uses the same transition start and 0.4-second interpolation as the group. `WarHorseMode` retains the original membership, with stamina present.

The signet is Customizable UI Replacer's static Dark Souls sunlight emblem. Its `AstrolabeTexturedSymbol` export has only one unnamed art placement. It has no hour, centre, or month clips. The build copies that symbol's art dependencies without changing them. There is no time feed or clock code.

## Build

Run from the repository root:

```text
python tools/recreate/es-ui/build.py --ffdec <ffdec.jar>
```

The build rejects changed input movies before exporting scripts. It applies only the checked-in patches and the HUD core methods. FFDec and temporary exported scripts stay outside the repository. Generated movies, compiled scripts, the light-flagged plugin, and the build audit go to `dist`.

The input movies are from Customizable UI Replacer. The repository contains no complete third-party movie or art. Wabbajack must distribute the generated HUD movie as a patch against the original download, not as a new archive of the author's files.

The plugin contains only a start-game-enabled presentation quest and its forced player alias. It changes no stats, perks, or game settings. The alias sends the three maxima after initialization, on save load, on HUD creation, and when a half-second comparison detects a change.

## Development scope

This step is for `Dev - Classic` only. `Elder Souls - UI` must win `interface/hudmenu.swf` over Customizable UI Replacer. Less Intrusive HUD II, A Matter of Time, and their preset writers must not run in that profile. Widget Mod, Souls Quick Menu, and the other SkyUI widgets remain unchanged for the next step. The release profile is not changed.

## Measurement

With the development game loaded at the requested resolution, run:

```text
python tools/recreate/es-ui/verify_game.py --resolution 3840x2160 --output .scratch/ui/es-ui-step1/16x9 --maximum 300 --label max-300
```

The check changes actor values only in that test session. It waits for the Papyrus feed, reads the real clips' global bounds through `GetESUIMetrics`, and compares their pixel positions and widths with the content rectangle. It also captures the actual rendered frame and rejects a mismatched render resolution. The JSON report records every offset. Native capture's fidelity warning concerns golden-image comparisons, not the clip-bound measurements.

The build also pins the base MCM preset plugin. It removes its 173 Less Intrusive HUD global overrides and its `LessIntrusiveHUD.esp` master. The writer checks every retained record for typed equality after serialization. The cleaned plugin overrides the original only from the new UI mod. The original preset has no A Matter of Time master.

`verify_game.py` also checks every available native preset clip's registration point and scale. Timeline-only quest clips report their availability rather than fabricating bounds while absent.

The verifier records failed native checks before returning a nonzero exit code. It separately checks the frame ends, original fill, and frame background within one pixel. It checks equal right endpoints for equal maxima. Historical failed measurements are not overwritten by a passing summary.

Add `--prompt` only with the `ClassicSmoke` QASmoke fixture. It moves the test character to face the Dragonborn ammunition container, waits for the real target callback, and records the visible target-name and item-information bounds with a screenshot crop. It preserves the base preset's disabled key icon.

`python tools/recreate/es-ui/verify_fade.py --output .scratch/ui/es-ui-step1/fade-final` records all five real alphas in one UI task per sample while opening and closing the engine's TweenMenu. Add `--capture` for a native frame requested during the transition. Native screenshot writes can stall the renderer, so use the run without capture for the timing interval.
