# Death screen movie

The death screen draws the centered original lettering and a separate black hold in the UI layer. The native death menu owns timing and respawn. The movie owns only layer alpha and viewport layout.

## Build

Run from the repository root with FFDec 26.6.0. The builder checks both compiler JAR hashes, the source ZIP hash, and the original RGBA DDS hash. It embeds that transparent lettering bitmap with its own shape and linked sprite. It builds twice, compares bytes, verifies the one-frame 1280x720 SWF8 header and single-bitmap tag list, exports AS2, and runs the exported code's behavior tests.

```powershell
python tools/recreate/death/build_screen.py --ffdec .scratch/ezmenu-tools/ffdec/ffdec.jar --source-archive ".scratch/death-swf/provenance/Soulsborne Replacer-22463-1-0-1547062394.zip" --stage .scratch/death-swf --preview .scratch/death-swf
python -m pytest tools/recreate/death/test_screen.py -q
```

The default stage is `.scratch/death-swf`. It contains `Interface/ElderSouls/DeathScreen.swf` with the original lettering embedded. The unchanged DDS remains at `textures/ElderSoulsDeath/youdied.dds` only so Wabbajack can match an ordinary source asset to the Nexus archive. The movie does not load that file. `screen-build.json` beside the movie records hashes, checks, and the SWF release artifact.

## Root API

The AS2 movie has these root functions:

- `setLayer(name, alpha, durationMs, requestId)` targets `youDied` or `black`. Alpha is normalized to 0 through 1. Each layer has one tween; a new request replaces its previous tween. Time uses Flash's monotonic `getTimer()`.
- `clear()` cancels both tweens and sets both alphas to zero without completion callbacks.
- `resize(width, height)` fills the supplied viewport. The movie also uses `Stage.scaleMode = "noScale"`, top-left alignment, and a Stage resize listener.

The native menu registers these `FxDelegate` callbacks before playback. The movie calls `flash.external.ExternalInterface.call` with the callback name, numeric response ID 0, and then the payload arguments. `FxDelegate` consumes the response ID before the handler sees the payload. No external `GameDelegate` AS2 class is needed.

- `DeathScreenReady()` runs on the first enter-frame tick after the linked embedded art has been attached and laid out.
- `DeathScreenLayerDone(name, alpha, requestId)` runs on an enter-frame tick after applying the exact final alpha. Zero-duration requests also wait for that tick. The native caller rejects stale request IDs.
- `DeathScreenError(message)` reports failed embedded-art initialization or an invalid layer request. Initialization failure does not report readiness.

The title's parent clip uses additive blending. Its child attaches the linked `ESDeathLettering` sprite, which contains the embedded transparent bitmap. There is no runtime image URL, MovieClipLoader, or standalone DDS dependency. The black vector rectangle is above the title and extends one UI pixel past every viewport edge to avoid antialiased edge leakage. Neither layer uses the vanilla HUD's fading state. No vanilla AS2 class or third-party movie is reused.

The fitted lettering occupies about 842 by 147 pixels at 1280x720. Its size scales with viewport height, without aspect-ratio stretching. It stays centered at 16:9, 21:9, and 16:10. The old camera-space lower offset is intentionally not retained, as agreed with the native-menu owner.

## Source and distribution

The lettering comes from [You Died SE by PhysicsFish](https://www.nexusmods.com/skyrimspecialedition/mods/22463), optional file 77757, **Soulsborne Replacer by butidigress**. The mod description and file description credit butidigress. The ZIP SHA-256 is `4b26939635da3ad86525098a653a164b9c59fd190b6053fddb75d8671d9c0a31`.

The source DDS is the archive's original RGBA8 texture, SHA-256 `40422663d7f3dc7707c28940817a2742d545a0ede831b7e180997fb3d6986c12`. The builder preserves its alpha and converts the pixels to Flash's premultiplied ARGB storage. The old list texture is an opaque-black BC1 derivative, SHA-256 `1cad56c5387af409ba284d93baf795e78ffb5bd1c16b4a5f4497d775b98e5e3d`. Compositing the optional DDS over black reproduces that lettering. The original main file 77670 has different Resident Evil lettering. Nexus 26761 supplies a scripted addon that requires You Died SE; it is not the art source.

The curator selected build-time embedding in the built SWF, superseding the earlier external-only approach and pixel-publication restrictions. The SWF can ship as a built artifact with PhysicsFish and butidigress credited in README. Original archives, DDS files, and exported pixels stay outside the public source repository.

Wabbajack must download Nexus 22463 file 77757 during the player's installation, not only during the build. Keep the unmodified source DDS in the one `Elder Souls - Death` mod as an ordinary from-archive asset. It is installation-source material, not a runtime movie dependency. Without `--source-archive`, the builder reuses or fetches the archive into the selected `MO2/downloads` with its Nexus `.meta`, using the existing download client through `apply.py`'s archive functions. The death installer retains the staged DDS path and hash check. At list compilation, confirm that the DDS resolves as from-archive against that Nexus download. There is no separate art mod and no `apply.py` change.

The command above uses the scratch ZIP for offline work and does not write to MO2. The final installation build must omit `--source-archive` so normal source acquisition supplies the downloads archive and meta. Run that build during the death mod's installation, while holding the game-slot claim.

## Offline preview

`--preview` adds a separate, scratch-only AS2 host adapter after the production action tag. Both the action bytes and embedded bitmap definitions stay unchanged. The adapter exposes the root API to the browser and draws a blue in-movie backdrop. The browser page implements named host callbacks and verifies the numeric response ID. Ruffle renders the actual embedded lettering; there is no PNG URL substitution or runtime texture request.

```powershell
npm install --prefix .scratch/death-swf/renderer @ruffle-rs/ruffle@0.8.0 --ignore-scripts --no-audit --no-fund
python -m http.server 8766 --bind 127.0.0.1 --directory .scratch/death-swf
```

Open `http://127.0.0.1:8766/` in Chromium. Wait for the `DeathScreenReady` entry in `window.events`. Use `player.ruffle().callExternalInterface('setLayer', 'youDied', 1, 0, 1)` to show the title and the same call with `'black'` to cover it. Capture the viewport at 1280x720 and 2560x1080 as `title-WIDTHxHEIGHT.png` and `both-WIDTHxHEIGHT.png`, then run:

```powershell
python tools/recreate/death/verify_screen_preview.py .scratch/death-swf
```

The pixel check requires centered lettering at the fitted size, unchanged scene pixels outside the letters, and every black-hold pixel equal to zero. It also compares the preview's embedded definitions with the production movie. The exported-AS2 tests cover 16:10 layout, tween interruption, cancellation, deferred completion, and embedded-art initialization failure.

Ruffle proves additive composition against another clip in the movie, not against Skyrim's framebuffer. The native menu's runtime gate must show the title alone over the real scene in both first and third person before raising black. No game is launched by this builder or preview.
