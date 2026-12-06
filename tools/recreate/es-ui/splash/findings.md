# Main-menu splash

The goal is to show Elder Souls' existing splash without camera skew or AE logo replacement at any aspect ratio.

## Build contract

`build.py` exports `build(ffdec: Path, output: Path, verify: bool = False) -> dict`. `output` is the shared `es-ui/dist` root. Pass the same FFDec jar as the HUD builder. FFDec 20.1.0 was used for the offline checks. The CLI requires `--ffdec <ffdec.jar>`; it does not introduce a machine-specific tool setting.

```text
python tools/recreate/es-ui/splash/build.py --ffdec <ffdec.jar> --verify
```

The builder writes one game file, `interface/startmenu.swf`.

It also writes `splash-build-audit.json`, `splash-build.log` and, with verification enabled, `splash-verification/frame/1.png`. These are build evidence, not mod payload. The CLI's `--verify` checks a second independent build for identical output hashes.

## Logo meshes

The UI ships no `meshes/interface/logo` files. The movie's black layer and splash cover the whole visible stage, so the 3D logo scene that `MistMenu` renders underneath is never seen. Replacing the logo meshes crashed the 1.6.1170 main menu twice in game:

- An empty root `NiNode` crashed while the menu loaded its scene. `MistMenu` reads the root's first child without checking the child array (ID 52322+0x1A9, called from 52307+0x109), and an empty root has no array.
- The vanilla meshes with every `BSTriShape` app-culled crashed while rendering (ID 77386+0x40B, from 52727+0x6BA and 52308+0xAA). With nothing drawn, no vertex shader has been bound when the renderer reads the current shader's vertex description from `RendererShadowState` (ID 388819 at +0x348), which is null.

The menu therefore needs a logo it actually draws. The vanilla AE logos and the Main Menu Replacer's `logo.nif` are left as they were before Elder Souls - UI.

## Inputs and artwork

The source movie is the winning Dear Diary 3.0 `interface/startmenu.swf`, pinned in `INPUTS`. The illustration comes from `Elder Souls - Main Menu Replacer/textures/interface/objects/Mainmenuwallpaper.dds`. The pinned `logo.nif` names that texture. The mod is a list-owned integration with no Nexus identity in its metadata. This is not a new claim of ownership over its underlying illustration.

No illustration, source movie or source mesh is stored in the repository. The builder reads them from the selected instance through `tools/reconstruct/paths.py`. Built files remain under the ignored dist directory. Wabbajack must distribute the built movie as a patch against its source, not as a newly hosted artwork download.

The texture is a padded 2048-square BC1 sRGB image. Its illustration rectangle is cropped at `(0, 376, 2048, 1384)`. The crop keeps its proportions at 1280 by 630 inside a black 1280 by 720 canvas. A 64-unit fade at each horizontal edge joins the surrounding black. The builder does not stretch the illustration to fill the canvas.

The movie adds a black layer at root depth 1 and the splash at depth 2. The existing `MenuHolder` moves to depth 3. All original definitions, imported assets and initialization bytecode remain byte-for-byte unchanged. Only the root frame action, root placement depth and background color change. The root action computes one uniform scale from `Stage.visibleRect` and updates at initialization and resize. The menu buttons remain above the splash and retain their original handlers.

Keep `Elder Souls - Main Menu Replacer` enabled. It supplies the original menu music. This builder writes no music file and changes no music setting.

## Wallpaper grade

The Scaleform splash draws above the 3D scene, so ENB does not grade it. The builder applies `grade_parameters.json` to the pinned original texture before the existing crop, resize and fades. The grade combines a nine-term RGB polynomial with a brightness-weighted Gaussian blur blend, thresholded additive glow and radial vignette. It changes no ENB setting.

`grade_wallpaper.py` renders the saved grade into `.scratch/menu-grade/graded-wallpaper.png`. It requires NumPy, OpenCV and Pillow. Refitting also requires SciPy. Pass `--fit <previous-grade-fit.json> --reference <settled-reference.png> --previous <previous-proposal.png>` to reuse the fixed homography and jointly fit the colour and spatial parameters. Evidence images are hash-pinned in the parameter JSON; no source illustration or screenshot is checked in.

The evidence command compares the reference, previous proposal and new grade on the same 1280 by 720 aligned grid. It writes a side-by-side, unscaled knight, torch and fog crops, and `metrics.json`. Its artwork mask excludes title, menu, black borders and cursor; its eroded mask excludes mask boundaries from the grayscale Laplacian. Spatial holdout tiles report colour error outside the fit samples. These metrics describe one captured frame, not pixel-exact or temporal parity.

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

The graded splash was checked through MO2 in `Dev - Classic` at 1280 by 720 and 1920 by 540 with ENB loaded. The settled artwork matched the compiled bitmap, and the 32:9 window kept a centred 960 by 540 splash with equal black sides. The larger-resolution and input rows below remain separate checks.

| Resolution | Check | Expected result |
|---|---|---|
| 1920 by 1080 | Open the main menu and wait through the normal logo cycle. | The Elder Souls illustration stays visible with no 3D Skyrim or AE logo. The original menu music continues. |
| 1920 by 1200 | Open the main menu. | The 16:9 splash has equal black bands above and below. The illustration keeps its proportions. |
| 2560 by 1080 | Open the main menu. | The splash is centred with equal black side areas and soft inner-edge fades. |
| 7680 by 2160 | Open the main menu. | The splash occupies the centred 3840 by 2160 area, with 1920-pixel black sides. The image is not skewed. |
| Each resolution | Hover, navigate and activate New, Continue, Load and their confirmation/back controls. | The existing buttons remain visible and clickable above the splash. |
| Each resolution | Return to the main menu after gameplay; test a supported window resize. | The splash returns and recalculates its centred rectangle without altering menu behavior. |
| Each resolution | Observe ENB startup text. | The ENB banner behavior is unchanged. No supported hiding setting was found. |
