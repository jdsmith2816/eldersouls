# Regenerate Classic's LOD chain

Read [patch order](patch-order.md) and [landscape repairs](landscape.md) first. Finish source repairs before this procedure. Never edit generated DynDOLOD records. Retain the accepted grass cache except for the three approved worldspaces regenerated below.

Use the installed xLODGen beta 132 and DynDOLOD/TexGen Alpha-222.1. Preserve the December 3 mesh and billboard settings. Correct the terrain resources and their gamma, then refresh only Darkend, the Reach, and Wyrmstooth grass before DynDOLOD.

## Reserve the instance

1. Finish offline work before claiming the MO2 slot. Obtain the coordinator's go-ahead before deleting output or starting a generator.
2. Claim the slot with `python tools/dev/lane.py claim main --who LodChain4 --wait`. Keep the claim across the generators and profile changes.
3. Ensure all MO2, Skyrim, TexGen, DynDOLOD, and xLODGen processes are closed. Never close another agent's session.
   The closure gate uses `lane.py`'s shared MO2 slot. Isolated flat-lane games do not use usvfs and do not block this chain; never close another agent's flat-lane game.
4. Keep the source load order fixed until installation. The helper records the release profile's hashes and refuses changed profile files.

All commands below run at the repository root. `ES_MO2` must be unset for Classic in `MO2`. The helper honors `ES_MO2`, but this release run must not target `lanes/original`.

## Delete old generated output first

1. Run `python tools/upgrade/lod_chain.py inventory`. Review every deletion target.
2. Resolve any `overwrite_lod` or `automatic_masters` findings before continuing. `MO2/overwrite` beats every mod. The helper lists LOD meshes, terrain/LOD/DynDOLOD textures, billboards, LODSettings, generated plugins, DynDOLOD data, and grass cache files there. It refuses to clean or probe while any remain. Move only reviewed stale output outside MO2; never delete unrelated overwrite files.
3. Run `python tools/upgrade/lod_chain.py clean` only after approval. This deletes the generated contents below, but preserves the installed mod's `meta.ini`.
4. Do not launch a gameplay profile while the installed output is empty. The later grass-generation profile is prepared separately.

The current deletion inventory is:

| Folder | Files | Bytes | Contents |
|---|---:|---:|---|
| `Outputs/LOD/xLODGen` | 47,617 | 6,188,504,573 | Terrain meshes and textures |
| `Outputs/LOD/TexGen` | 4,036 | 300,784,564 | Object textures and tree/grass billboards |
| `Outputs/LOD/DynDOLOD` | 3,030 | 12,288,013,058 | Object/tree/grass LOD, underside, DynDOLOD.esm, DynDOLOD.esp, Occlusion.esp |
| `Outputs/LOD/xLODGen-tamriel-before` | 3,744 | 691,616,340 | Obsolete pre-resource Tamriel terrain |
| `MO2/mods/Elder Souls - LOD Output` | 54,684 | 18,777,305,451 | Installed union, including metadata |

Regenerate the inventory rather than treating these counts as required output counts. There are no separate installed TexGen, xLODGen, or occlusion output mods. Do not delete `Elder Souls - Grass Cache`, DynDOLOD Resources SE 3, HD LODs Textures, Majestic Mountains - LOD Pack, or other source mods. DynDOLOD regenerates grass LOD from the accepted cache after its approved partial refresh.

The clean command pins each accepted CGID file in `.scratch/lod-chain/run.json`. A second full rebuild needs a new `--state` directory, passed before the subcommand. Do not reuse old verification receipts.

## Prepare terrain-only resources

1. Locate `MO2/mods/xLODGEN - SSE Terrain Tamriel/SSE-Terrain-Tamriel.esm`. Use this reviewed 1.5.3 input, not a second terrain-resource variant.
2. Use Cathedral Landscapes' **LODGEN Textures for v3**, Nexus mod 21954, file 101693. The existing download is `MO2/downloads/LODGEN Textures for v3-21954-3-0-1564812305.7z`.
3. Use the extracted Cathedral mod root `.scratch/lod/terrain-source-mod`. If it is missing, extract the download outside MO2. Its root must contain `textures/landscape`, not another enclosing folder.
4. Use Majestic Landscapes' archived **xLODGen Textures 1.02**, Nexus mod 41857, file 229363. Do not substitute the 2.0 resource for Classic's 1.02 main mod. The downloaded archive is `.scratch/lod-chain/majestic-xlodgen-1-02.7z`; its SHA-256 is `226f6e074a1fee267ae5ee235ac83dd127c5e79116e548b705b92a6602b14d66`.
5. Use the extracted Majestic mod root `.scratch/lod-chain/majestic-resource-mod/data`. Its 14 generation-only diffuse textures are hash-pinned alongside Cathedral's 23 files in `tools/upgrade/lod_inputs.json`.
6. Run `python tools/upgrade/lod_chain.py stage terrain`. This creates `Dev - LOD Generation` from the release profile without copying saves or enabling DevBench. Override an extracted root with `--resource "MOD=PATH"` if needed.

The helper enables `xLODGEN - SSE Terrain Tamriel`. It places `SSE-Terrain-Tamriel.esm` immediately after Dragonborn.esm in `loadorder.txt` and first among optional plugins in `plugins.txt`, which omits the implicit official masters. It disables the combined LOD output and removes old generated plugin entries from the generation profile.

Place `(TEMP) Cathedral Landscapes - xLODGen` immediately after Cathedral Landscapes in MO2 priority, and `(TEMP) Majestic Landscapes - xLODGen` immediately after Majestic Landscapes. In the reverse-order `modlist.txt`, each temporary mod goes immediately before its parent. Do not move Cathedral's resources above Majestic. The original 1.5.3 list also gave Majestic priority over Cathedral. Majestic currently overrides 22 of Cathedral's 23 resource paths, so forcing Cathedral to win would generate terrain unlike the full textures used in game.

[Majestic's author](https://www.nexusmods.com/skyrimspecialedition/mods/41857) requires its special xLODGen textures during terrain generation, then removal of those textures. Its [archived files](https://www.nexusmods.com/skyrimspecialedition/mods/41857?tab=files&category=archived) retain the version-matched 1.02 resource. Use its neutral gamma of 1.00 rather than applying STEP's Cathedral-specific 1.25 adjustment to Majestic's winning textures.

The normal Cathedral and Majestic mods and their plugins stay active. The temporary texture sets and SSE-Terrain-Tamriel.esm form one terrain-only input set. Disable every member before TexGen, grass caching, DynDOLOD, or gameplay. [Cathedral's author](https://www.nexusmods.com/skyrimspecialedition/mods/21954?tab=files) and [STEP's LOD setup](https://stepmodifications.org/wiki/SkyrimSE:2.3#LOD_Setup) also require disabling Cathedral's LODGEN textures after terrain generation.

Stock Game currently has no `Skyrim.ccc` and no physical `cc*.esm`, `cc*.esl`, or `cc*.esp` files. Its builder excludes Creation Club content. The clean and probe commands recheck `Skyrim.ccc` and refuse any listed plugin that is present, rather than assuming that `plugins.txt` is the complete order.

## Generate terrain with xLODGen

1. Launch `python tools/dev/lane.py launch main --who LodChain4 --doing "LOD terrain input audit" --profile "Dev - LOD Generation" --exe "LOD input audit"`.
2. Check `.scratch/lod-chain/terrain-probe.json`. The probe must succeed through MO2. It validates both temporary resource sets, hashes every intended winning virtual landscape texture, and checks the virtual terrain plugin. `terrain-prepared.json` records each texture's intended provider, allowing later landscape replacers to retain priority.
3. Launch `python tools/dev/lane.py launch main --who LodChain4 --doing "xLODGen terrain" --profile "Dev - LOD Generation" --exe xLodgen` after closing MO2 as described below. Do not change the prepared profile between the probe and generator.
4. Select every offered worldspace. Confirm `zAoMVigilantWorld` is selected. The previous checkbox batch missed it.
5. Enable **Terrain LOD** only. Disable Objects, Trees, Height maps, Occlusion, Specific chunks, and Seasons.
6. Confirm the settings below in all four LOD tabs. The installed `MO2/tools/xLODGen/SSELODGen.ini` already holds them. Capture the options before starting.
7. Click **Generate**. Wait for `LOD generation done.` before closing the generator.
8. Close MO2 with `python tools/dev/lane.py launch main --close --who LodChain4 --keep-claim`.
9. Run `python tools/upgrade/lod_chain.py verify terrain --log MO2/tools/xLODGen/SSELODGen_log.txt`.
10. Review the saved log and every diagnostic. Install the accepted terrain with `python tools/upgrade/install_lod.py xLODGen`.

`lane.py launch` refuses an already running MO2. Between the input-audit launch and each generator launch, close MO2 through `launch main --close --who LodChain4 --keep-claim`. Closing it does not change the prepared profile. Do not release the claim.

The executable uses `MO2/tools/xLODGen/xLODGenx64.exe` with `-lodgen -SSE -D:"<selected Stock Game>/Data" -o:"<repo>/Outputs/LOD/xLODGen"`. `tools/upgrade/tools.toml` owns these arguments. Generate outside MO2 and Stock Game.

| Setting | LOD4 | LOD8 | LOD16 | LOD32 |
|---|---:|---:|---:|---:|
| Mesh quality | 0 | 4 | 6 | 0 |
| Optimize unseen | Off | 550 | 550 | 550 |
| Diffuse size | 256 | 256 | 256 | 2048 |
| Normal size | 256 | 256 | 256 | 2048 |
| Diffuse mipmaps | On | Off | Off | Off |
| Normal mipmaps | Off | Off | Off | Off |
| Gamma | 1.00 | 1.00 | 1.00 | 1.00 |

Build meshes, diffuse textures, normal textures, and baked normal maps. Use BC7 Quick for diffuse and normals, maximum vertices 32767, vertex color 1.00, brightness 0, contrast 0, and default diffuse/normal size None. Enable Protect Borders at LOD4. Disable Hide quads, Raise steepness, Bake specular, and shadows. The INI encodes Optimize Unseen 550 as `TerrainWaterDeltaLOD8/16/32=23`; confirm the displayed value rather than writing 550 into those keys.

These retain the previous run's [STEP terrain mesh and texture-size settings](https://stepmodifications.org/wiki/SkyrimSE:2.3#Generate_terrain_LOD), with gamma corrected for the selected Majestic resource. `stage terrain` backs up the tool INI and writes all four gamma settings; the native-log verifier checks them. Do not add ACMOS or a road painter. [xLODGen's manual](https://dyndolod.info/Help/xLODGen) requires a clean output folder because existing output textures can cause generation to be skipped.

## Generate textures and billboards with TexGen

1. With MO2 closed, run `python tools/upgrade/lod_chain.py stage texgen`. This disables the terrain ESM and both temporary texture sets, then enables the newly installed terrain output.
2. Launch **LOD input audit** as above. Check `texgen-probe.json`. Close MO2 while keeping the claim.
3. Launch `python tools/dev/lane.py launch main --who LodChain4 --doing "TexGen textures and billboards" --profile "Dev - LOD Generation" --exe TexGen`.
4. Confirm the saved preset and capture the options. Use the settings below.
5. Click **Start**. Wait for `TexGen completed successfully`. Choose **Exit TexGen**, not Zip, so the working folder remains available to the installer.
6. Close MO2 while keeping the claim. Run `python tools/upgrade/lod_chain.py verify texgen --log MO2/tools/DynDOLOD/Logs/TexGen_SSE_log.txt`.
7. Review the latest session's summary. Never click Ignore on a load-order collision or an old-output warning.
8. Run `python tools/upgrade/install_lod.py xLODGen TexGen` to expose both fresh layers to DynDOLOD.

Use `TexGenx64.exe -SSE -D:"<selected Stock Game>/Data" -o:"<repo>/Outputs/LOD/TexGen/"` through MO2. Alpha-222.1 reads `Edit Scripts/DynDOLOD/Presets/DynDOLOD_SSE_TexGen.ini`. The online manual's `_TexGen_Default.ini` name did not load on the previous run. A filename alone is not proof; check the options and debug log.

Use stitched and rendered object base size 256, billboard units per pixel 11.0, minimum 32, maximum 1024, and Default BC7 Quick formats. Enable Grass, Tree, HD Tree, and Rendered billboards. Keep HD Grass disabled for the current ordinary grass textures. Use direct/ambient 100/10 for Grass, 170/60 for Tree and HD Tree, and 100/95 for Rendered. Keep smoothness 0. `BillboardsUnitsPerPixel=110` in this preset means 11.0 in the UI.

These preserve the December 3 run's HD settings. They are not a claim that today's 2560x1440 release setting is 1080p. Do not silently replace the accepted preset with a different resolution preset during this correction. Consult [TexGen's manual](https://dyndolod.info/Help/TexGen) before any separate quality change.

## Refresh only the approved grass worlds

The cache finished on December 3 at 00:18:13 local time. The expanded LAND repair was installed on December 5 at 06:24:05 UTC. Run `python tools/upgrade/lod_grass_risk.py` to reproduce the per-cell comparison against the pinned pre-install Bonemist baseline.

The measured changes affect 27 LAND cells in cached worldspaces and 203 boundary vertices. No interior vertex changed. Darkend's XJKislandWorld has six changed cells, with a maximum of 352 units; arnimaDUPLICATE003 has sixteen, up to 72 units; WyrmstoothWorld has three, up to 64 units; Tamriel has two, at 64 and 24 units. The JSON report lists every cell's maximum and whether that cell has a CGID. These are terrain deltas, not measured grass displacement.

The coordinator approved regenerating only `XJKislandWorld`, `arnimaDUPLICATE003`, and `WyrmstoothWorld`. Keep Tamriel and every other world's cache. The 44 tree overrides change only Initially Disabled; base, position, rotation, scale, and other fields are unchanged. Their removal adds no grass obstacle. An old empty footprint under a removed tree does not require another cache run.

Pause flat-lane deployments and launches during this grass step. They copy Stock Game, including `PrecacheGrass.txt` while it exists, and would inherit grass generation and the temporarily absent ENB wrapper. Resume them only after the trigger is absent and the original ENB wrapper hash is restored.

1. Complete TexGen and its verification first. Keep the MO2 claim and close MO2.
2. Run `python tools/upgrade/lod_grass.py stage`. This backs up the three old world caches, hides the accepted cache only in `Dev - LOD Generation`, enables the 1280x720 dev window, and creates a temporary GrassControl.ini override.
3. Confirm `Only-pregenerate-world-spaces=XJKislandWorld;arnimaDUPLICATE003;WyrmstoothWorld` in that override. Keep density 50, maximum grass types 15, scale 1.0, raycast mode 0, height 150, depth 5, layers `1 2 13 20 31`, and the original skip list. The helper uses NGIO's documented allowlist, not a release-profile change.
4. Launch `python tools/dev/lane.py launch main --who LodChain4 --doing "targeted grass input audit" --profile "Dev - LOD Generation" --exe "LOD grass input audit"`. The probe must see the targeted INI and no old CGIDs in the virtual Grass folder.
5. Close MO2 while keeping the claim. Run `python tools/upgrade/lod_grass.py arm` to create `Stock Game/PrecacheGrass.txt`.
6. Launch `python tools/dev/lane.py launch main --who LodChain4 --doing "Darkend Reach Wyrmstooth grass cache" --profile "Dev - LOD Generation" --exe SKSE`.
7. Watch the new `NGIO-NG.log` and the marker. Require progress in exactly the three allowed worlds, the native `Grass generation finished successfully!` line, and removal of the marker. Do not load a save or run grass generation in the release profile.
8. Close the game and MO2 while keeping the claim. Run `python tools/upgrade/lod_grass.py install`. Its default log is the generation profile's `logs/SKSE/NGIO-NG.log`; pass `--log` if the profile-log plugin used the standard Documents location.
9. Check `grass-verified.json` and `grass-replacement-plan.json`. They record every replaced old and new CGID hash, counts, and the unchanged remainder. The installer changes only the approved worlds, clears its consumed overwrite files, and updates the accepted pins. It writes the verified receipt only after `Stock Game/PrecacheGrass.txt` is absent and the restored `d3d11.dll` matches its pre-generation SHA-256. Tell the coordinator that flat-lane work can resume.
10. Continue with `stage dyndolod` below. This recreates the generation profile from release inputs and discards the temporary grass settings.

The grass stage temporarily moves ENB's entry DLL outside Stock Game, as the proven cache run did. On interruption, run `python tools/upgrade/lod_grass.py restore` with the game and MO2 closed before handing off the slot. Keep failed output and logs for investigation. Do not install a partial cache or regenerate Tamriel as a recovery step.

[No Grass In Objects](https://www.nexusmods.com/skyrimspecialedition/mods/42161) documents the per-world allowlist in its shipped GrassControl.ini. The selected 2.3.1 binary supports 1.6.1170; no grass-setting or DLL upgrade is part of this run.

## Generate DynDOLOD and occlusion

1. With MO2 closed, run `python tools/upgrade/lod_chain.py stage dyndolod`.
2. Launch **LOD input audit**. Check `dyndolod-probe.json`. It must see fresh terrain meshes and TexGen billboards. Close MO2 while keeping the claim.
3. Launch `python tools/dev/lane.py launch main --who LodChain4 --doing "DynDOLOD High and occlusion" --profile "Dev - LOD Generation" --exe Dyndolod`.
4. Select all offered worldspaces. Enable Candles and FXGlow, then click **High** to load the installed rules, including the prior run's tree and map customizations. Confirm the rules below. Capture the options and the bottom of the rule grid.
5. Confirm all settings below. Click **OK**.
6. Wait for every LODGen child process. Require `LODGen... generated object LOD for <world> successfully` for each selected worldspace, `Occlusion.esp completed successfully`, and `DynDOLOD plugins generated successfully`.
7. Click **Save & Exit**. Do not exit without saving or use Zip. Confirm the log records all three plugin saves.
8. Close MO2 while keeping the claim. Run `python tools/upgrade/lod_chain.py verify dyndolod --log MO2/tools/DynDOLOD/Logs/DynDOLOD_SSE_log.txt`.
9. Review `MO2/tools/DynDOLOD/Summary/DynDOLOD_Index.html` and every latest-session diagnostic before installing.

Use `DynDOLODx64.exe -SSE -D:"<selected Stock Game>/Data" -o:"<repo>/Outputs/LOD/DynDOLOD/"` through MO2. The saved preset is `Edit Scripts/DynDOLOD/Presets/DynDOLOD_SSE_Default.ini`. Do not copy old Alpha-33 rule files over the installed Alpha-222.1 rules.

Preserve these list-specific `DynDOLOD_SSE.ini` options under `[DynDOLOD]`: `Wizard=0`, `FlatLODWithNormalMapVertexColor=0.55`, `Grass=1`, `DoubleSidedTextureMask=mountain,mtn`, and `TerrainUnderside=1`. Keep `Expert=1` and `Level32=1`.

Use these options:

- Enable Object LOD, Ultra tree LOD, Dynamic LOD, Glow windows with High, large-reference bug workarounds, upgrade NearGrid large references to FarGrid, and fake lights for child worlds. Keep separate standard Tree LOD off.
- Set NearGrid 11 and FarGrid 21. Keep global fake lights off.
- Use maximum tile sizes 1024 for LOD and tree billboards, 256 for full textures, and 128 for grass. Keep brightness adjustments 0.
- Set the tree rule to LOD4 Level0, LOD8 Billboard4, LOD16 Billboard1, LOD32 Billboard6, VWD TREE, FarLOD. Set the catch-all rule to Level0, Level1, Level2, Level0, FarLOD. Retain all other installed High/Candles/FXGlow rules.
- Enable Grass LOD, mode 1, density 60 percent. This thins LOD placements; it does not change the accepted density-50 grass cache.
- Enable terrain underside, quality 8, height 500. Keep Seasons and snow generation off.
- Generate Occlusion Data and a separate Plugin, quality 3. Keep OcclusionHeight 0, OcclusionRadius 100, default mode `-TVDT -Flat +Border`, and Tamriel's `-Flat +Border` override.

The catch-all's LOD32 Level0 is not a transcription error. The December 3 `presets-prepared/DynDOLOD_SSE_Default-saved-by-ok.ini` explicitly records `Level0,Level1,Level2,Level0`. Pristine Alpha-222.1 `DynDOLOD_SSE_high.ini` has only the three static levels and no explicit LOD32 column. The installed High file carries the prior STEP map override. Keep that recorded choice for this run, rather than describing it as an upstream default. The captured `DynDOLOD-refresh-options.png` also confirms Object LOD enabled, standard Tree LOD disabled, and Ultra enabled.

Generate occlusion in this DynDOLOD run, after terrain and object LOD. Do not reuse the old Occlusion.esp. [DynDOLOD's occlusion documentation](https://dyndolod.info/Help/Occlusion-Data) describes this as equivalent to xLODGen occlusion. The original 1.5.3 package shipped no separate Occlusion.esp or occlusion output mod. Its lost LOD archive prevents proving whether TVDT was embedded or which UI generated it. Do not present the 2021 STEP xLODGen occlusion instructions as evidence of the original list's actual run. The December 3 Classic run used DynDOLOD's separate Occlusion.esp; preserve that choice.

## Install and check

1. With MO2 closed, run `python tools/upgrade/install_lod.py xLODGen TexGen DynDOLOD`. Later layers win. This mirrors their exact union into `Elder Souls - LOD Output` and removes files absent from the union.
2. Run `python tools/upgrade/lod_chain.py finish`. It verifies the accepted cache pins, including the approved three-world replacement, checks installed plugin hashes, and enables DynDOLOD.esm, DynDOLOD.esp, and Occlusion.esp in `1. Elder Souls` and `Dev - Classic`.
3. Keep DynDOLOD.esm after all other masters, before the first non-master. Treat `.esm` and `.esl` extensions as masters even without the TES4 flag; an `.esp` with the ESM flag is also a master. Keep DynDOLOD.esp and then Occlusion.esp last.
4. Run `python tools/upgrade/install_lod.py --dry-run xLODGen TexGen DynDOLOD`. Require zero copies and removals.
5. Run `python tools/upgrade/pack_lod.py audit`. It verifies `tools/upgrade/lod_loose_overrides.json` against the generated bytes and checks that no remaining packed path would be overridden by an active loose source. Then run `python tools/upgrade/pack_lod.py pack`. Any missing or changed pin, or any new unprotected shadow, requires review before continuing. Do not change source mods or approve a rendering change to make packing pass.
6. Run `python tools/upgrade/pack_lod.py install`, then `python tools/upgrade/pack_lod.py installed`. Both generated DynDOLOD plugins and Occlusion.esp must keep their original hashes.
7. Run `python tools/audit/tree_review_gate.py .scratch/tree-build2/current-audit/approvals.json --require-installed`. Do not change approvals or patch generated output to satisfy this check.
8. Confirm the terrain ESM, both temporary terrain texture sets, and the temporary grass configuration are disabled in gameplay profiles. The temporary mods stay installed but disabled for input auditing. Do not launch the generation profile as a gameplay session.
9. Release the slot with `python tools/dev/lane.py release main --who LodChain4` when no more MO2 work is needed.

The BSA packer follows the [FaceGen archive convention](facegen.md#package). It separates textures, uses an uncompressed partition budget of 1,950,000,000 bytes, and rejects actual archives at or above 1,960,000,000 bytes. Each archive pair uses a matching `Elder Souls - LOD001.esp`-style empty light-flagged loader. The loader comes from the checked CAO template, not a missing-output reconstruction dummy. Active gameplay profiles load the empty loaders immediately before DynDOLOD.esp, leaving Occlusion.esp last.

The approved hybrid keeps exactly 1,239 generated paths loose at the output mod's existing priority. Their paths and SHA-256 hashes live in `tools/upgrade/lod_loose_overrides.json`. Without these overrides, loose files from DynDOLOD Resources, Cathedral Landscapes, HD LODs Textures, Skyrim 3D Trees, and other source mods would beat the packed output. Keeping the generated files loose also preserves intentional higher-priority winners such as A Quality World Map. No source mod changes are required.

All other meshes and textures enter the BSAs. SKSE data, LODSettings, and other required loose files stay loose. The plan and installed receipt record `retained_loose` and the pinned manifest's path and hash. Verification checks every archived byte and rejects extra, missing, or changed loose meshes/textures. DynDOLOD.esm, DynDOLOD.esp, and Occlusion.esp retain their original hashes. Keep the generator layers outside MO2. Do not run `install_lod.py` after BSA installation; it would restore the loose layout and remove the BSAs.

The packer resolves every generated path through mounted archives and MO2 loose priority before and after installation. `vfs-before.json`, `vfs-after.json`, and `vfs-comparison.json` must show the same winning mod and SHA-256 for every path in every gameplay profile that enables the output.

The verifier isolates the last session of append-only logs. It checks every active plugin's `File loaded` line, the correct Data path, completion, worldspace coverage, occlusion, and plugin saves. The current expected worldspace list is in `tools/upgrade/lod_inputs.json`. Terrain worlds with no useful LAND must still have been attempted; the previous log reported this for LabyrinthianMazeWorld and TOKMountainPassWorld.

Native generator logs do not identify the winning MO2 loose-texture provider. A Cathedral plugin load line does not prove that LODGEN textures were active. Each verified receipt includes the separate MO2 VFS probe. The terrain probe requires the ESM and both temporary texture sets, while later probes reject them. Every probe checks overwrite again. BSA packing and installed verification repeat the shadow audit for archived paths and verify the exact retained-loose manifest. Preserve the probes, native logs, options captures, and diagnostic dispositions.

MO2 normalizes profile files at startup. It adds newly discovered disabled mods, replaces comments, and removes missing disabled plugins. Generation receipts therefore pin the ordered enabled mods, enabled plugins, and loaded-plugin order; they also retain raw hashes for diagnosis. Any active-input change still fails. The release profile remains byte-hash pinned for the whole run. If a minimized probe exits without its success receipt, read the matching `terrain-probe-error.json`, `texgen-probe-error.json`, `dyndolod-probe-error.json`, or `grass-probe-error.json` before launching a generator.

On this host, Python's fast file-metadata query reported virtual plugins missing even after their byte reads and SHA-256 checks succeeded. The probes use real header reads for plugin visibility and real hash comparisons for fresh-layer samples. Grass enumeration uses `scandir` and byte reads. Do not replace these with `Path.is_file()` or treat a metadata-only result as proof that an MO2 file is absent.

## Replace the published LOD assets

Read [Wabbajack packaging](wabbajack.md) first. Publishing generated assets does not authorize publishing the `.wabbajack` list.

1. Before packing, preserve the old LOD and grass-cache entries from `Outputs/wabbajack output/assets/manifest.json` and the current GitHub release asset list. Record names, byte sizes, SHA-256 hashes, and URLs. Use tag `classic-assets-2026-12-03` unless the coordinator changes it.
2. Package the regenerated mods with `python tools/wabbajack/package_assets.py --tag classic-assets-2026-12-03 --only "Elder Souls - LOD Output" --only "Elder Souls - Grass Cache" --pack --facegen-ready --stage-downloads --output-dir Outputs/lod-release`.
3. Keep the existing independent 7z-part convention around the installed BSAs and required loose files. Each release part has a content-derived name and is smaller than GitHub's 2 GiB limit. The release packager rejects oversized BSAs and permits only the complete, hash-matching pinned loose mesh/texture set. It verifies extracted payload hashes and stages archives and `.meta` files in `MO2/downloads`.
4. Upload the new archives listed in `Outputs/lod-release/manifest.json` with `gh release upload classic-assets-2026-12-03 <archive-paths> --repo jdsmith2816/eldersouls`. Do not upload JSON receipts or `.meta` files as release assets.
5. Download every new archive through its unauthenticated public `directURL`. Compare its byte size and SHA-256 against the packaging receipt and the staged local archive. The `.meta` stores the URL, not a hash; the receipt owns the expected SHA-256. Verify the meta URL points at the bytes just checked.
6. Delete only superseded LOD and grass-cache asset names from the same release with `gh release delete-asset classic-assets-2026-12-03 <old-name> --repo jdsmith2816/eldersouls --yes`. Subtract new names from old names first, since unchanged content can retain its old asset name.
7. Move only the superseded LOD and grass-cache archives and their active `.meta` files out of `MO2/downloads` to `Outputs/lod-release/superseded`. Preserve old receipts and the replacement mapping. Do not alter unrelated assets or metas.
8. Report old and new names, byte sizes, SHA-256 hashes, and public verification. Check whether a tracked asset list or `tools/wabbajack/sources.py` names an old LOD asset before changing it. Do not add an asset-name convention beside the packager.

Terrain, TexGen, DynDOLOD, occlusion, and regenerated grass LOD share `Elder Souls - LOD Output`, so they publish together. `Elder Souls - Grass Cache` also needs publication because three worlds changed. Its unchanged worlds must retain their prior CGID hashes.

## Avoid the previous failures

- The original 1.5.3 `.wabbajack` contains only profile `1. Elder Souls`. It has `-xLODGEN - SSE Terrain Tamriel`, not a saved LOD-only profile. Disabled in gameplay does not mean disabled during terrain generation.
- It shipped one `Elder Souls - LOD Output` with ten BSAs, DynDOLOD.esm, DynDOLOD.esp, and BSA-loader plugins DynDOLOD0, DynDOLOD00, DynDOLOD01, DynDOLOD012, DynDOLOD0123, DynDOLOD01234, and DynDOLOD012345. It shipped the grass cache separately as `Elder Souls - Grass Cache Output`. Do not retain the old loader plugins in the new loose output.
- The December 3 initial terrain run omitted SSE-Terrain-Tamriel.esm. Its transcript records a later Tamriel-only correction with the plugin and Cathedral resource enabled. The curator still requested a complete clean correction. Do not treat that supplemental run as acceptance for this release.
- The first TexGen attempt stopped at Forceful Tongue's Update.esm record-signature collision. Later source repairs allowed it to run. Do not bypass a recurrence.
- The first TexGen preset filename did not load. Confirm displayed settings, not a prepared filename.
- A refresh saw old generated stitched textures and refused them. Delete installed and working output before starting; expose only the newly accepted earlier layers.
- The earlier TexGen report found missing upstream grass/tree normal maps. Its investigation is retained in `.scratch/lod/texgen-missing-textures.json`. Review current messages against their source files instead of assuming every new warning is the same issue.
- Source message repairs and later placement patches made earlier DynDOLOD output stale. Finish those inputs before regeneration. [DynDOLOD's generation instructions](https://dyndolod.info/Generation-Instructions) require source fixes, not patches to generated output.

## Scoped script checks

The coordinating agent runs these before accepting the preparation commit:

```text
python -m unittest discover -s tools/upgrade -p test_lod_chain.py
python -m unittest discover -s tools/upgrade -p test_pack_lod.py
python -m unittest discover -s tools/upgrade -p test_lod_grass.py
python -m unittest discover -s tools/wabbajack -p test_wabbajack.py
python tools/check_paths.py
```

A successful fixture check is not a completed LOD rebuild. After the real chain succeeds, create the project skill at `.omp/skills/lod-chain/SKILL.md` with this guide and these scripts as its procedure.
