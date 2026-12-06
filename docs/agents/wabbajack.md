# Wabbajack

Read this guide before you compile or test-install the list, write download metas, or publish release assets. `AGENTS.md` holds the boundaries for Wabbajack output, test installs and publishing.

## Downloads and metas

- Write missing download `.meta` files from the 1.5.3 list's sources and report Wabbajack blockers: `python tools\reconstruct\write_metas.py` (report `.scratch\download_metas.md`); validate with `python tools\reconstruct\check_wj_meta.py`.
- In Wabbajack 4, a `manualURL` must pass `ServerWhitelist.yml` the same way a `directURL` does.
- The ENB download needs `directURLHeaders=Referer:http://enbdev.com/download_mod_tesskyrimse.htm`; enbdev.com answers only with its download page as Referer.
- `[General] matchAll=<archive>` in a mod's `meta.ini` makes Wabbajack patch that mod's renamed or edited files from that archive.
- Read the Nexus OAuth token only through `nexus_token()` in `tools\reconstruct\download.py`. It refreshes the token 300 s early under the lock file `nexus-oauth-refresh.lock` beside the Wabbajack CLI. The refresh token rotates on use, so every process that shares Wabbajack's token store must hold that lock while it refreshes. The token backup is `.scratch\wj-token-backup\nexus-oauth-info`.
- Runtime dependency updates keep the Nexus file ID in `tools/upgrade/manifest.toml` and the archive's `.meta` together. The manifest pins archive SHA-256 hashes. Select runtime-specific payloads explicitly; Papyrus Extender's `AE1170` payload supports Classic, while its `AE` payload targets a newer runtime.

## Compile

`tools\wabbajack\compile.py` excludes Creation Kit files through the instance's record under `.scratch\facegen\editor-deployment`. It refuses to prepare settings if it finds editor files but no matching record. Restore the record for that instance before compiling.

The default `python tools\wabbajack\compile.py` writes settings under `Outputs\wabbajack output` and checks shipped PDB sources. It does not resolve every installed file or run a compile. Only `--run` starts Wabbajack.

`AUTHORED_INLINE` in `compile.py` names the list-owned repairs that ship inside the `.wabbajack`, including the Death compatibility plugins. Add a new repair there only when it follows that policy. Native recreations, including the water material fix, keep their published-release-asset policy. `package_assets.py` discovers enabled manifest `source` mods, but its inventory alone is not a downloadable source. Stage and publish their archives and download metas before compiling.

`FNIS.esp` in `Elder Souls - Nemesis Output` is an inlined Nemesis compatibility proxy. Recover it through the original Nemesis XPMSE detector and its shipped `fnis_sse` template, not a reconstruction dummy. `Synthesis.esp` retains its original inline policy. Package `Elder Souls - ALLGUD Output` as a generated release asset with `package_assets.py --only "Elder Souls - ALLGUD Output" --pack --facegen-ready --tag classic-assets-2026-12-03 --stage-downloads`. Its real plugin and generated meshes must ship together; the plugin alone has no inline exception.

A `CreateBSA` with zero `TEMP_BSA_FILES` directives means stale rows in Wabbajack's local `GlobalVFSCache5`. Delete those rows; the backup is `.scratch\wabbajack\GlobalVFSCache5.backup.sqlite`.

## Release assets

Name release assets with letters, digits and dashes only. GitHub collapses repeated dots in asset names, and the stored URL then returns 404.

The LOD release guard requires every loose mesh and texture pinned in `tools/upgrade/lod_loose_overrides.json`, with matching SHA-256 hashes. It rejects other loose meshes and textures and BSAs at or above 1,960,000,000 bytes. Required loose SKSE data remains allowed.

`Elder Souls - Death - Recovery Animations` is never hosted. `NEVER_HOST` in `package_assets.py` excludes it from inventories and patch-failure fallbacks even when its manifest entry has been removed.

Package the enabled Death mods separately with `python tools/wabbajack/package_assets.py --death-only --pack --source-commit <SHA> --tag classic-assets-2026-12-03 --stage-downloads`. Build and install that commit first with diagnostics disabled. The command reruns the installer's verify gate and compares every installed payload against its plan and `installed.json` receipt. It rejects unplanned files, reconstruction dummies, and HKX files.

The Death packer stages copies and rejects a payload or receipt change during packaging. It can read those files while a game runs. The installer still requires the destination instance to be closed.

Each Death archive carries the repository license and a third-party content notice. The DLL archive also carries the combined GPL-3.0 license, CommonLib exceptions, linked-library notices, and `SOURCE.zip`. The source ZIP records the exact commit, build inputs, and hash-checked dependency sources. Upload the generated `CommonLibSSE-NG-Source-<submodule SHA>.zip` once beside the native archives. `SOURCE.zip` links to that asset. `OWN_LICENSE` in the shared `package_native.py` helper selects the repository license file.

Package the UI with `python tools/wabbajack/package_ui.py --source-commit <SHA> --tag classic-assets-2026-12-03 --stage-downloads`. It checks the complete installed payload against the UI build audit and the DLL against the native build. The UI and Death packers use the same native license and source helper. The generic packer refuses a bare UI or Death archive.

The published UI payload contains only its list-owned DLL, INI, presentation quest, SEQ, player script, and player source. It excludes every SWF and the controlmap. The compiler must source those files from their original downloads or the player's game files, never from the UI release archive. Check the emitted directive and source archive for each excluded path.

Package the other native targets with `python tools/wabbajack/package_plugins.py --plugin <target> --source-commit <SHA> --tag classic-assets-2026-12-03 --stage-downloads`. Repeat `--plugin` for multiple targets. The plugin table includes the recreations, SPID's patched 4.4 port, and the water material fix. Build only the selected CMake targets first. Packaging refuses DLLs that differ from the installed files, preserves the installed payload, and adds license, notice, and corresponding-source files only to the archive. SPID retains its upstream MIT license in the notices and source. The generic asset packer refuses bare native DLL archives.

## Test installs

The Wabbajack 4 GUI writes the primary monitor's physical pixel dimensions into `SSEDisplayTweaks.ini` and `SkyrimPrefs.ini`. A CLI install keeps the shipped 2560x1440 values, so check the shipped display settings in a CLI install. Display Tweaks' `[Render] Resolution` overrides SkyrimPrefs' `[Display] iSize W` and `iSize H` in the list's borderless mode.
