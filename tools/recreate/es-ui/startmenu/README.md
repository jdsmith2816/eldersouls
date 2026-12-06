# Main menu placement presets

Build the diorama menu from Skyrim 1.6.1170's `interface/startmenu.swf` in `Skyrim - Interface.bsa`.
The builder verifies the movie's SHA-256 before it writes an output.
SkyUI does not supply this movie.
The installed Classic menu still comes from the separate Dear Diary-based splash builder until the diorama integration replaces it.

## Build a preset

Use Java and FFDec 20.1.0.
The builder verifies both FFDec JAR hashes.

```text
python tools/recreate/es-ui/startmenu/build.py --preset stock
python tools/recreate/es-ui/startmenu/build.py --ffdec <ffdec.jar> --preset bottom-center
python tools/recreate/es-ui/startmenu/build.py --ffdec <ffdec.jar> --preset left-column
```

Each command writes `.scratch/menu-swf/<preset>/interface/startmenu.swf` and `audit.json`.
`--output` selects another directory beneath `.scratch/menu-swf`.
`--input` accepts an exported copy of the same pinned game movie.
Without `--input`, the builder reads the selected instance's game archive.

With no fade, entry-filter, or logo-hiding option, `stock` copies the input byte for byte and does not require FFDec.
`bottom-center` fits the visible main-list entries between 35% and 65% of the viewport width and between 77% and 97% of its height.
`left-column` fits them between 6% and 31% of the width and between 52% and 92% of the height.
Both presets respect the safe-area margins.
They preserve the original proportions and do not enlarge the list.
An empty high-depth frame driver applies placement after the authored menu children advance, so their transition offsets cannot restore the old list position.
Non-stock presets center each label within the column without changing its font family or size.
Both diorama presets place the character, save, and confirmation panels within the central 16:9 region, or the whole viewport when narrower.
The column is centered at 12.5% of that region's width and fits within 21% of it.
At 16:9 this is unchanged; wider displays keep the pages beside the diorama instead of against the screen edge.
The original animation offsets and hint text are retained.
The main list uses the bottom-center band while a page is open, including in `left-column`, so it cannot overlap the page column.

`--page-layout left-dock` is the default page layout described above.
`--page-layout in-place` centers the character, save, and confirmation pages above the bottom-center list.
The page backing ends at 75% of the viewport height, just above the list.
The page contents fit within 448 logical pixels of width and 60% of the viewport height without enlargement.
The main list dims to 25% while a page is open.
The in-place layout replaces the native full-height panel backgrounds with a content-sized, 35%-opaque black backing.

`--hide-bethesda-logo` hides only `MenuHolder.Menu_mc.Logo_mc`, the Bethesda Game Studios clip in the bottom-left corner.
This option defaults on for the diorama presets and off for `stock`.
`--no-hide-bethesda-logo` keeps it.
`VersionText` is a separate field at the native bottom-right position; the builder preserves its supplied text and formatting.

`--hide-disabled-creations` removes the Creations entry only when the game marks it disabled.
This option defaults on for the diorama presets and off for `stock`.
`--no-hide-disabled-creations` keeps the original entry.
An enabled Creations entry is never removed.

`--no-splash` has no effect on this input.
The vanilla movie has no `ESUIBlack` or `ESUISplash` clips.
This flag does not remove vanilla interface content, advertisements, or prompts.

Only the root frame action changes.
The builder copies every other SWF tag from the input without reserializing it.
Fonts, entry selection, platform prompts, menu states, and the other menus retain their original code and artwork.

## Hide unsettled startup frames

`--fade-in HOLD,FADE` holds a black overlay for `HOLD` seconds, then fades it out over `FADE` seconds.
Both values use seconds.
The hold can be zero; the fade must be positive.
The overlay is disabled for mouse input and disappears when the fade ends.
Without this option, `stock` remains byte-identical to the input.

```text
python tools/recreate/es-ui/startmenu/build.py --ffdec <ffdec.jar> --preset bottom-center --fade-in 0,1 --wait-for-ready --ready-timeout 20
```

`--wait-for-ready` holds black until native code invokes `_root.ESMenuReady()` with no arguments.
The movie then applies the requested hold and fade.
A missing readiness callback starts the same hold and fade after `--ready-timeout`, which defaults to 20 seconds.
Native code can invoke `_root.ESMenuPending()` to extend this fallback to at least 120 seconds from movie initialization.
Repeated calls do not restart a fade or extend the deadline further.
Timed mode does not require either callback.

The one-second fade in this command is a test value, not an approved shipping default.


## Run the builder tests

Set `FFDEC` to the FFDec 20.1.0 JAR, then run:

```text
python tools/recreate/es-ui/startmenu/test_build.py
```

The tests require the local game archive.
Without `FFDEC`, the placement rebuild and compiled fade tests are skipped.
The tests check stock identity, changed-input rejection, output containment, deterministic placement output, and preservation of every non-root tag.
The fade check executes the methods exported from the compiled movie.
It checks callback idempotence, the missing-callback timeout, the extended pending timeout, and removal of the overlay.
The compiled layout checks restore the list position through Load opening, save confirmation, and closing frames.
They also check the page panels' authored alpha, the in-place backing, and the dimmed list.

## Package the output

The generated movie belongs in `Elder Souls - UI/interface/startmenu.swf` when the diorama is integrated.
Package it as a Wabbajack patch against the pinned game archive member.
Do not publish the game movie or its exported scripts in this repository or as a standalone release asset.
The existing full UI build still calls the old splash builder; running it does not select these presets.
