# Elder Souls agent guide

Elder Souls is a Soulsborne-flavoured Skyrim SE modlist, last released through Wabbajack as v1.5.3 (2021, runtime 1.5.97). Its downloads were lost; the instance was reconstructed from the original `.wabbajack` with `tools\reconstruct`. The current goal is **Elder Souls Classic**: the same list on runtime 1.6.1170 with no mechanics changes, compilable and installable through Wabbajack 4 as a checkpoint while a fuller overhaul is built separately.

## Layout

The repo root holds the gitignored instance, so every path derives from one root (`tools\reconstruct\paths.py`) and Wabbajack, which compiles only `MO2\`, never sees repo files. Machine-specific tool locations live in the gitignored `tools\local.toml` (template `tools\local.example.toml`); repo files never name a workstation path (`python tools\check_paths.py`).

| What | Where | Tracked |
|---|---|---|
| Player-facing install guide and release history | `README.md`, `CHANGELOG.md` | yes |
| Wabbajack listing assets (banner image) | `list\` | yes |
| Creation Kit reference guides | `docs\guides\creation-kit` | yes |
| Classic instance, release candidate (portable, MO2 2.5.2, release profile `1. Elder Souls`) | `MO2\` | no |
| Reconstructed 1.5.3 reference on 1.5.97, read-only | `lanes\original` | no |
| Archives every instance installs from | `MO2\downloads` | no |
| Game used by MO2 | `MO2\Stock Game` (1.6.1170, with the Creation Kit deployed) | no |
| Reports, Wabbajack output, the original 1.5.3 list (`wabbajack output\eldersouls.wabbajack`) | `Outputs\` | no |
| Wabbajack test installs | `Validation\` | no |
| Generated state, caches, BSA staging, analysis working files | `.scratch\` | no |
| Reconstruction scripts; curated inputs in `data\` | `tools\reconstruct` | yes |
| Address Library ID resolver and audit | `tools\re` | yes |
| In-game test profiles | `tools\dev` | yes |
| Native plugin recreations (CommonLibSSE-NG superbuild) | `plugins\<name>` | yes |
| Markdown link check (CI) | `.github\workflows\links.yml` | yes |
| Work tracking | GitHub issues on `jdsmith2816/eldersouls` | n/a |
| Machine-specific tool locations (Wabbajack 4 install) | `tools\local.toml` | no |

## Boundaries

- Close MO2 in the instance you are editing, not in every lane; MO2 rewrites `modlist.txt`, `plugins.txt` and `loadorder.txt` when it exits. `.scratch\reconstruct\profile_backup` holds the 1.5.3 profile files.
- Never write Wabbajack logs or output inside `MO2\`; the compiler scans the whole instance. Use `Outputs\wabbajack output`.
- Never run a test install over the instance; install into `Validation\`.
- Header-only dummy plugins (listed in `.scratch\reconstruct\dummies.json`, `CNAM` "RECONSTRUCTION DUMMY") stand in for missing generated plugins and must never ship.
- `MO2\mods\DevBench (dev only)` is a test harness with an unauthenticated localhost server. Enable it only in the `Dev - *` profiles; never in `1. Elder Souls`, never in the list.
- Never publish the `.wabbajack` (no Wabbajack gallery listing, no public download) until the curator has stress-tested the list. Release assets the list downloads may be published.
- The repo is public. It never holds other authors' full files of any type (scripts, SWFs, meshes). Keep builders and patches against hash-pinned inputs, and build the outputs into `.scratch` or a build folder.

## Mechanics rule

Classic changes no mechanics. For each 1.5.97-only native plugin, in order of preference:

1. A build of the same mod for 1.6.1170 (same author, or an official NG port of the same code).
2. A different mod, only when it is shown to reproduce the original behavior with the list's settings.
3. A recreation in `plugins\<name>` that reproduces the original and reads its original config.

Recreated: zxlice BackStab and Parry, zxlice hitStop, Simple Lock-On, Gameplay Tweaks (the six features the preset enables), Better Stealing, MiscFix, Stagger Direction Fix. Replaced: Enhanced Invisibility 1.4.2 (1.6.1170 option, `iUninterruptedActions = 1`, `iMakeUndetectable = 0`, rendering fixes off) for both Uninterrupted mods; EVLaS for DVLaSS (visual only).

Recreated DLLs and the list's own generated outputs are published as GitHub release assets. Other authors' files that Nexus no longer serves get manual-source metas. Re-host one only with its author's permission, listed in `tools\wabbajack\sources.py` and credited in `README.md`.

Versions: keep each 1.5.3 version unless the runtime forces a change. A forced upgrade takes the newest version that keeps 1.5.3 behavior and adds no masters and no Creation Club content. Tools (xEdit, DynDOLOD, Synthesis, the Creation Kit) use their latest versions.

## Runtime

- Target 1.6.1170. `MO2\Stock Game` holds real 1.6.1170 files, built from the current Steam install (1.7.104) with binary patches that Wabbajack ships as game-file patches, so installers need only a current Steam Skyrim and every tool reads the same files. 1.6.1170 leaves the fewest native plugins without a build.
- SKSE 2.2.6, not 2.2.8: newer loaders reject Address Library plugins built before 2025-05-26 that lack the format-5 flag.
- "Cleaned Vanilla ESMs" holds Quick Auto Clean output of the 1.6.1170 masters, produced by patch rather than by an xEdit run.
- USSEP stays at 4.2.4b (the 1.5.3 version) for Classic; moving to a current release is post-Classic work.

## Commands

- Rebuild or repair the 1.5.3 reference from archives: `ES_MO2=lanes/original python tools\reconstruct\install.py` (resumable; reports to `Outputs\reports`). This tool, `placeholders.py` and `fix_ds3_names.py` refuse to write into `MO2`.
- Keep MO2's panes intact with placeholders: `ES_MO2=lanes/original python tools\reconstruct\placeholders.py`.
- Reapply English DS3 names after a DS3 reinstall: `ES_MO2=lanes/original python tools\reconstruct\fix_ds3_names.py`.
- Restore the exact 1.5.3 DS3 outputs in the closed Classic instance from the manual 1.1.5 archive and original list patches: `python tools\reconstruct\restore_ds3.py`. This verifies all recoverable output hashes, backs up replaced files under `.scratch\ds3\backup`, and omits the unused New Armoury patch and the unreferenced `wp_a_1013` textures, which cannot be rebuilt from that source.
- Classify SKSE plugins by declared runtime: `python tools\reconstruct\skse_audit.py [FOLDER]`.
- Launch MO2 or one of its executables with `python tools\dev\lane.py launch main [--profile "Dev - Classic"] [--exe SKSE]`. This uses Explorer and a windowless VBScript to start MO2 minimized without activation; an MO2 started as a child of the calling shell can fail to spawn virtual-file-system processes ("Cannot start ...: access denied").
- Regenerate behaviors: run the MO2 executable `Pandora`. It runs unattended with the patch selection in `MO2\mods\Elder Souls - Pandora Output\Pandora_Engine\ActiveMods.json` (recovered from the 1.5.3 Nemesis cache; `tools\reconstruct\data\behavior_patches.json`) and writes only to that mod. The output folder comes from the manifest overlay `tools\upgrade\overlay\Pandora Behaviour Engine+\Settings.json`; Pandora 5.0.0-beta ignores the `--output` argument, so keep the overlay.
- Apply Classic's mod list changes (installs, mod and profile INI pins, overlays, Stock Game root files, enables and disables in every profile): `python tools\upgrade\apply.py` (MO2 closed; reads `tools\upgrade\manifest.toml`). Preview without touching MO2: `--dry-run`. Report config drift between each 1.5.3 mod and its successor: `python tools\upgrade\drift.py`.
- Rebuild Dear Diary's custom-skill label fix before applying the manifest: `python tools\recreate\csf-ui\build.py --ffdec <ffdec.jar>`. The build reads the pinned Dear Diary 3.0 Extended UI menu from the selected instance and writes only build artifacts under `tools\recreate\csf-ui\dist`. The manifest installs its StatsMenu above Dear Diary without replacing the Wood and Paper assets.
- Write missing download `.meta` files from the 1.5.3 list's sources and report Wabbajack blockers: `python tools\reconstruct\write_metas.py` (report `.scratch\download_metas.md`); validate with `python tools\reconstruct\check_wj_meta.py`.
- Build every SKSE plugin: `plugins\build.cmd [--target <name>]` (configures, builds, installs to `plugins\dist\<plugin>\SKSE\Plugins`). Concurrent builds serialize with `flock plugins\.build.lock`.
- Check NG runtime-dependent base calls and upcasts before plugin builds: `python tools\re\ng_abi_lint.py [plugin-dir ...]` (exit 1 on a hit; use the suggested `As...()` accessor). Run the lint fixtures with `python tools\re\ng_abi_lint.py --self-test`; print the header-derived base/accessor list with `--list-bases`.
- Audit every Address Library pair, patch byte row and call-site table in `plugins\*\src`: `python tools\re\audit_ids.py [plugin-dir ...]` (exit 1 on a mismatch; run after any address change).
- Map one 1.5.97 Address Library ID to 1.6.1170: `python tools\re\addrlib.py <seId>[+offset] ...`. Both tools read `.scratch\re`: local copies of both executables (the 1.6.1170 exe is the Steam 1.7.104 exe patched with Runtime Swapper's `0032_SkyrimSE.exe_forward.hdiff` via `hpatchz`) and the 1.6.1170 Address Library database `runtime1170\versionlib-1-6-1170-0.bin`.
- Build the 1.6.1170 Stock Game and cleaned masters from the Steam install: `python tools\upgrade\stock_game.py build --boaw <dir> --boaw-clean <dir> --out <dir> --cleaned <dir>` (the extracted Skyrim Runtime Swapper "Best of All Worlds" and "BoAW-Clean" packages, Nexus 189855; patches are applied once, never at launch).
- Assemble the closed Classic instance from the verified game and cleaned-master inputs, the original list's root extras, and `manifest.toml`: `python tools\upgrade\stock_game.py assemble --stock .scratch\stock-1170 --cleaned .scratch\cleaned-esms-1170`. It never installs editor payload from Steam or the original list, including CK64Fixes' WinHTTP proxy. It removes caches and other files the list never installed and keeps a Creation Kit that `creation_kit.py` deployed. It is safe to rerun.
- Deploy the Steam Creation Kit and pinned CKPE: `python tools\upgrade\creation_kit.py [--adapter N]` (all lanes closed). The optional adapter index belongs to the authoring machine. The command preserves the game executable and masters, records editor files under `.scratch\facegen\editor-deployment`, and sets 2048 tint with NIF/DDS export enabled and TGA/automatic export disabled. The Creation Kit stays installed; `tools\wabbajack\compile.py` ignores every recorded editor file. Launch it as the MO2 executable `Creation Kit` (`ckpe_loader.exe`).
- Before launching CK for generation, hide existing loose target faces with `python tools\facegen\loose.py hide`. MO2 otherwise directs writes to their original mod instead of `overwrite`. After closing CK and MO2, restore them with `python tools\facegen\loose.py restore`. The hash-checked originals remain under `.scratch\facegen\hidden` until restoration; generated faces stay in `overwrite`. Chargen presets and the Player base record are excluded because CK does not export their FaceGen. The audit also excludes headless DefaultRace/invisible actors and zero-headpart males of specific mannequin or creature races whose defaults are empty or use fixed non-tint meshes. Preserve those excluded actors' shipped FaceGen providers. The player's face is built from the save at runtime.
- Package generated FaceGen with the lane closed: `python tools\facegen\package.py --prepare`, then `--open-cao` and press Run once in Cathedral Assets Optimizer, then `--verify` and `--install`. Archives stay under 1.96 GB and load through light-flagged empty plugins. Beasts and children stay loose. Then run `python tools\facegen\providers.py --apply`: a generated pair replaces another mod's loose FaceGen unless no generated pair exists or the loose face uses textures only its own mod ships, because loose files override archives.
- CKPE loads through `winhttp.dll` in the Stock Game root, and Skyrim 1.6.1170 also loads that file and `CKPE.dll`. The game ran normally with them loaded. The compiled list never contains them.
- Check that no repo file names a workstation path: `python tools\check_paths.py`.
- Rebuild the in-game test profile `Dev - Classic` after a plugin build: `python tools\dev\dev_profiles.py --classic` (MO2 closed). This builds it from the release profile plus DevBench and the dev window, enables development Papyrus logs, and imports missing release and `lanes\original` `Dev - Original` saves without overwriting existing dev saves. The 1.5.3 profiles `Dev - Original` and `Dev - Recreation` come from `ES_MO2=lanes/original python tools\dev\dev_profiles.py`.


### Classic archive and patch order

Close MO2, Skyrim, and DynDOLOD before changing Classic. Do not close a running session someone else started to free the instance.

1. Install the available source archives with `python tools\upgrade\apply.py`. This disables their 1.5.3 predecessors without deleting the originals.
2. Apply the plugin repairs with `python tools\fix\update_esm_collisions.py --apply`, then `python tools\fix\groupb.py --apply`. The Group B pass runs RoM, Serana, Soulmancer, and BeastHHBB in that order and threads the General Patch and Synthesis outputs between them. Without `--apply`, it stages and verifies under `.scratch\groupb\combined`; `--dry-run` also prints the installation plan without changing the lane. Replaced files are backed up under `.scratch\groupb\backup`.
   Run `python tools\fix\dyndolod_scripts.py`, then `python tools\fix\dyndolod_messages.py --apply`. The script repair restores Zulfardin's shipped Tribute vendor, which did not work in 1.5.3, and compiles OCW's shipped quest-dressing source with the Steam Creation Kit.
3. Regenerate behaviors, FaceGen, grass, and LOD only after those repaired plugins are installed. Generated outputs must reflect the final load order.
   After TexGen and DynDOLOD complete, close the lane and install their outputs with `python tools\upgrade\install_lod.py xLODGen TexGen DynDOLOD`.

`groupb.py` preserves its installed-original plugin inputs under `.scratch\groupb\combined\originals` before the first run. Keep that directory for repeatable rebuilds. The old mod folders remain read-only sources, not release providers. Do not compile or launch Classic between archive installation and the patch pass.

Run `python tools\fix\groupb.py --audit-only` to audit every active plugin's typed references and master order without rebuilding. It writes `.scratch\groupb\combined\applied-references.json` and exits nonzero if any issue exists. The staged pass records the original issues separately and refuses to apply if the replacements introduce another issue; it does not repair unrelated existing references.

### Lanes

- Create an independent full copy with shared downloads: `python tools\dev\lane.py create <name> [--from MO2]`.
- Launch an instance with `python tools\dev\lane.py launch main --profile "Dev - Classic" --exe SKSE`; omit `--exe` to open only MO2. Use a lane name such as `original` for a lane. The command disables MO2's splash screen and refuses if any MO2 or Skyrim process is running, printing its path.
- Close an instance with `python tools\dev\lane.py launch main --close`. It closes that instance's Skyrim first, using DevBench `qqq` after closing blocking menus, then `WM_CLOSE`, then timed termination. It then closes MO2 and answers MO2's exit dialog only after no Skyrim remains in that instance.
- Run only one MO2 at a time, machine-wide. MO2 processes share one usvfs instance across lanes; starting a second MO2 crashed a running game. Lanes remain useful for parallel file work, builds, and Python tools. Do not close a game someone else is running to free the slot.
- Re-mirror a lane from its recorded source: `python tools\dev\lane.py sync <name>`. This discards the lane's changes.
- Exchange two closed instances by renaming their folders: `python tools\dev\lane.py swap <name> MO2`. Rename a closed lane with `python tools\dev\lane.py rename <old> <new>`.
- Select a lane for repo tools with `ES_MO2=lanes/original`; in PowerShell, use `$env:ES_MO2='lanes/original'`. Unset it to return to `MO2`.
- Inspect lanes with `python tools\dev\lane.py list`; remove a closed lane with `python tools\dev\lane.py delete <name>`.
- Close MO2 and Skyrim only in a lane being synced, deleted, or swapped. The source can stay open during a copy.

## Toolchain

Visual Studio Build Tools 2022 (MSVC 14.44), Windows SDK, CMake, Ninja, LLVM, vcpkg, .NET 8/9 SDK, Python 3.11+ with `xxhash`, `lz4`, `pefile`, `requests`, `capstone`, `numpy` and hdiffpatch.

## Glossary

- **Classic**: the 1.6.1170 checkpoint of the 1.5.3 list with identical mechanics.
- **Recreation**: a CommonLibSSE-NG reimplementation of a 1.5.97-only native plugin that has no same-mechanics build for 1.6.1170.
- **Dummy**: a header-only placeholder plugin that keeps MO2's load order intact until the real file exists.
