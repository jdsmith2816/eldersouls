# Main-menu splash

The goal is to show Elder Souls' existing splash without camera skew or AE logo replacement at any aspect ratio.

## Build contract

`build.py` exports `build(ffdec: Path, output: Path, verify: bool = False) -> dict`. `output` is the shared `es-ui/dist` root. Pass the same FFDec jar as the HUD builder. FFDec 20.1.0 was used for the offline checks. The CLI requires `--ffdec <ffdec.jar>`; it does not introduce a machine-specific tool setting.

```text
python tools/recreate/es-ui/splash/build.py --ffdec <ffdec.jar> --verify
```

The builder writes `interface/startmenu.swf`, three derived meshes under `meshes/interface/logo`, and `textures/esui/menu-transparent.dds`.

It also writes `splash-build-audit.json`, `splash-build.log` and, with verification enabled, `splash-verification/frame/1.png`. These are build evidence, not mod payload. The CLI's `--verify` checks a second independent build for identical output hashes.

## Logo meshes

Before the Scaleform splash appears, the menu renders the Main Menu Replacer's raw wallpaper as a small, skewed 3D plane. The UI now derives `logo.nif`, `logo01ae.nif` and `logo02ae.nif` from the pinned source mesh, changing only its first texture-set path to `textures/esui/menu-transparent.dds`. This generated four-by-four RGBA texture has every channel zero. The existing alpha test rejects its pixels while the engine still draws the original geometry and binds its shader.

- An empty root `NiNode` crashed while the menu loaded its scene. `MistMenu` reads the root's first child without checking the child array (ID 52322+0x1A9, called from 52307+0x109), and an empty root has no array.
- The vanilla meshes with every `BSTriShape` app-culled crashed while rendering (ID 77386+0x40B, from 52727+0x6BA and 52308+0xAA). With nothing drawn, no vertex shader has been bound when the renderer reads the current shader's vertex description from `RendererShadowState` (ID 388819 at +0x348), which is null.

The menu needs a logo it actually draws. The derived meshes preserve all 256 vertices, 448 triangles, root children, shader properties and the NiAlphaProperty. Empty roots and app-culling are not alternatives. `python -m unittest discover -s tools/recreate/es-ui/splash -p test_logo.py` checks every non-texture block byte-for-byte and reverses the single path change to reproduce the entire original file exactly. No other author's mesh is stored in the repository. The standard UI manifest installs the generated files from the ignored dist directory. The graded movie and music provider remain unchanged.

The installed output reached the 1.6.1170 main menu with ENB at 1280 by 720 and 1920 by 540. The decoded startup MP4s show black scene pixels until the graded splash appears, with only ENB's unchanged startup text above them. The installed `startmenu.swf` is byte-identical to its pre-install copy. The original source mod, including `music/special/mus_maintheme.xwm`, is unchanged, and remains the music provider. The videos are silent; music preservation is established by provider and file hashes, not an audio comparison. Evidence is retained in `.scratch/menu-transition/production-report.md`.

## Inputs and artwork

The source movie is the winning Dear Diary 3.0 `interface/startmenu.swf`, pinned in `INPUTS`. The illustration comes from `Elder Souls - Main Menu Replacer/textures/interface/objects/Mainmenuwallpaper.dds`. The pinned `logo.nif` names that texture. The mod is a list-owned integration with no Nexus identity in its metadata. This is not a new claim of ownership over its underlying illustration.

No illustration, source movie or source mesh is stored in the repository. The builder reads them from the selected instance through `tools/reconstruct/paths.py`. Built files remain under the ignored dist directory. Wabbajack must distribute the built movie and derived meshes as patches against their sources, not as newly hosted third-party assets.

The texture is a padded 2048-square BC1 sRGB image. Its illustration rectangle is cropped at `(0, 376, 2048, 1384)`. The crop keeps its proportions at 1280 by 630 inside a black 1280 by 720 canvas. A 64-unit fade at each horizontal edge joins the surrounding black. The builder does not stretch the illustration to fill the canvas.

The movie adds a black layer at root depth 1 and the splash at depth 2. The existing `MenuHolder` moves to depth 3. All original definitions, imported assets and initialization bytecode remain byte-for-byte unchanged. Only the root frame action, root placement depth and background color change. The root action computes one uniform scale from `Stage.visibleRect` and updates at initialization and resize. The menu buttons remain above the splash and retain their original handlers.

Keep `Elder Souls - Main Menu Replacer` enabled. It supplies the original menu music. This builder writes no music file and changes no music setting.

## Wallpaper grade

The Scaleform splash draws above the 3D scene, so ENB does not grade it. The builder applies `grade_parameters.json` to the pinned original before its existing crop, resize and fades. A mild 5-pixel bilateral filter removes weak BC1 discontinuities before the existing colour polynomial and approved brightness-weighted softness. A degree-four spatial Bernstein gain/offset field then matches the listing banner's broad colour and atmospheric contrast. Its black gate keeps lettering black. The field transfers no banner pixels or high-frequency detail.

The reference is the native 1920 by 1080 `list/elder-souls.png`, not the bluer 1.5.3 menu capture. The parameter JSON pins its hash and source-to-banner homography. `grade_wallpaper.py` renders the saved grade into `.scratch/menu-grade2/graded-wallpaper.png`. NumPy, OpenCV and Pillow are required. `analyze_wallpaper.py --fit --current <baseline-720p-capture> --movie <baseline-startmenu.swf> --output .scratch/menu-grade2/refit` refits only the broad field and writes candidate parameters under `.scratch`; it never overwrites the tracked parameters. Refitting also requires SciPy. Spatial tile holdout does not establish parity with another capture.

`analyze_wallpaper.py` without `--fit` audits raw, polynomial-only, softness, glow, vignette, bilateral, bilateral-then-base and final source stages. It exports the actual lossless SWF bitmap, checks it against native runtime crops, and writes same-scale banner/current/proposal comparisons with 100 percent sky, water and knight crops. BC1 uses 4 by 4 blocks; the report includes 4 by 4 and secondary 8 by 8 lattice energy. High-frequency energy includes painted detail and is not a random-noise estimate. Source block metrics never compare the native DDS lattice with a resized screenshot.

The source sky has a measured 4-pixel boundary excess of 0.401 of 255. The polynomial alone raises it to 0.683; the complete old grade lowers it to 0.406. The glow and vignette do not explain an added grain layer. The baseline SWF uses `DefineBitsLossless2`, not JPEG; its pixels match the intended bitmap exactly, and the native runtime sky, water and knight crops match its embedded bitmap exactly. The dirt therefore contains source BC1 discontinuities retained through grading, rather than new SWF or game compression. The new source sky boundary excess is 0.169. The bilateral step changes native knight high-frequency RMS by less than one percent, so this is not a blanket blur of the illustration.

`spatial.vignette` remains an independent adjustment, currently 0.321, with a 0.161 lighter preview. `presentation.art_scale` is 1.0, preserving the existing 0.625 source scale. The 1.075 framing preview crops an illustration 7.5 percent larger and removes the side fade with `presentation.side_fade_width = 0`; the installed framing keeps the 64-pixel side fade. `analyze_wallpaper.py --stack <three-row-comparison>` writes independent vignette/framing previews and four-/five-row comparisons beneath its output folder. Pass `--proposal-capture <720p-capture>` to use a real runtime fourth row. Other variants remain labelled offline.

For a splash-only rebuild into an existing complete UI dist, use `python tools/recreate/es-ui/splash/build.py --ffdec <ffdec.jar> --verify`. Its audit records the grade parameter hash. The full UI build calls the same builder.

## ENB 0.499 banner

No documented INI key for hiding ENB's startup banner was found. Do not add an invented `ShowVersion`, `HideBanner` or similar setting.

The investigation checked the installed `enblocal.ini` and `enbseries.ini`, and the matching ENB 0.499 release archive's default INIs and `WrapperVersion/readme_en.txt`. The archive SHA-256 is `1479b31f8fa1f0f95174631a039edd2dbbfdf0737bc4c0f40f6286ec02c26819`.

- `[GUI] OpenOnStartup=false` controls the editor window, not the banner. The installed configuration already has it disabled.
- `[FPSCOUNTER] Enable=false` controls the FPS counter, not the startup banner. The installed configuration already has it disabled.
- `[FIX] IgnoreLoadingScreen=true` controls ENB effects in loading and custom menu screens. The 0.499 documentation's 0.475 change explicitly describes effects, not banner visibility. The installed configuration already has it enabled.

The [official 0.499 page](http://enbdev.com/mod_tesskyrimse_v0499.htm) describes no banner toggle. An [older banner discussion](https://forums.nexusmods.com/topic/1544658-how-to-disable-enbseries-text-at-start-of-game-starts-at-menu-and-continues-even-after-save-is-loaded/) reports an official refusal, but concerns Skyrim LE and is not proof about 0.499. Its linked official forum page now returns 404. The supported conclusion is that no documented 0.499 setting was found, not that an undocumented setting was disproved. No ENB INI or binary was modified.

## Offline verification

`--verify` parsed the built SWF, compared every original definition/import/initialization tag, checked the opaque embedded pixels and bitmap transform, and rendered its first frame. The rendered frame matched the intended full-size image pixel-for-pixel. The CLI's repeated build produced identical hashes. `python tools/check_paths.py` reported `0 workstation paths`.

The layout checks calculate these centred 16:9 rectangles. They are offline calculations, not game captures.

| Viewport | Splash rectangle `(left, top, width, height)` |
|---|---|
| 1920 by 1080 | `(0, 0, 1920, 1080)` |
| 1920 by 1200 | `(0, 60, 1920, 1080)` |
| 2560 by 1080 | `(320, 0, 1920, 1080)` |
| 7680 by 2160 | `(1920, 0, 3840, 2160)` |
| 1440 by 1080 | `(0, 135, 1440, 810)` |

## Later in-game checks

The banner-fit movie was installed through the release manifest and checked on the flat `Dev - Classic` lane at 1280 by 720 and 1920 by 540 with the actual ENB wrapper loaded. Real window captures match the compiled artwork exactly at 720p; the 540p viewport resize differs by about 0.22 of 255 per channel. The 32:9 window keeps a centred 960 by 540 splash at `(480,0)` with equal black sides. `compare_runtime.py <capture> --repeat <second-capture> --output .scratch/<report>.json` measures this delivery at the capture's native resolution. Compare repeat RGB pixels, not optional PNG alpha channels. Engine-native screenshots can omit ENB's overlay, so only a real window capture establishes that its startup text has expired. The larger-resolution and input rows below remain separate checks.

| Resolution | Check | Expected result |
|---|---|---|
| 1920 by 1080 | Open the main menu and wait through the normal logo cycle. | The Elder Souls illustration stays visible with no 3D Skyrim or AE logo. The original menu music continues. |
| 1920 by 1200 | Open the main menu. | The 16:9 splash has equal black bands above and below. The illustration keeps its proportions. |
| 2560 by 1080 | Open the main menu. | The splash is centred with equal black side areas and soft inner-edge fades. |
| 7680 by 2160 | Open the main menu. | The splash occupies the centred 3840 by 2160 area, with 1920-pixel black sides. The image is not skewed. |
| Each resolution | Hover, navigate and activate New, Continue, Load and their confirmation/back controls. | The existing buttons remain visible and clickable above the splash. |
| Each resolution | Return to the main menu after gameplay; test a supported window resize. | The splash returns and recalculates its centred rectangle without altering menu behavior. |
| Each resolution | Observe ENB startup text. | The ENB banner behavior is unchanged. No supported hiding setting was found. |
