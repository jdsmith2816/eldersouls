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

- Commit and push each verified unit as it lands, in its own logical commit. Do not let a day's work pile up uncommitted; the coordinating agent commits for its subagents.
- Close MO2 in the instance you are editing, not in every lane; MO2 rewrites `modlist.txt`, `plugins.txt` and `loadorder.txt` when it exits. `.scratch\reconstruct\profile_backup` holds the 1.5.3 profile files.
- Never write Wabbajack logs or output inside `MO2\`; the compiler scans the whole instance. Use `Outputs\wabbajack output`.
- Never run a test install over the instance; install into `Validation\`.
- Header-only dummy plugins (listed in `.scratch\reconstruct\dummies.json`, `CNAM` "RECONSTRUCTION DUMMY") stand in for missing generated plugins and must never ship.
- `MO2\mods\DevBench (dev only)` is a test harness with an unauthenticated localhost server. Enable it only in the `Dev - *` profiles; never in `1. Elder Souls`, never in the list.
- Never publish the `.wabbajack` (no Wabbajack gallery listing, no public download) until the curator has stress-tested the list. Release assets the list downloads may be published.
- The repo is public. It never holds other authors' full files of any type (scripts, SWFs, meshes). Keep builders and patches against hash-pinned inputs, and build the outputs into `.scratch` or a build folder.
- Every fix to another author's mod gets an entry in `tools/upgrade/fixes.toml` in the same change; run `python tools/upgrade/fixes.py check`.
- Fix merged content (zMerge outputs such as Monsters Merged and New Equippables Merged) in a patch plugin that is an input to the merge and overrides the source plugins' FormIDs. The one exception is Monsters Merged's Mihail sources (`MM - *`): they are the curator's own edited copies, so fix them directly. Either way, apply the same change to the shipped merge through its `map.json`, so merged FormIDs stay stable. Never override a merged plugin from a separate plugin. The installed zMerge never reads `fidCache.json`: a remerge reproduces the numbering only while the source records and their order are unchanged, so compare the new `map.json` against the old one after any remerge.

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
- Audit later overrides against every manifest replacement's old and new plugin fields without changing either instance: `python tools\upgrade\stale_forwards.py`. Verify staged repairs with `--overlay-dir ".scratch/groupb/combined/first/out/Elder Souls - Patches" --out ".scratch/stale-forwards/staged"`; repeat `--overlay-dir` or `--overlay <plugin>` for other active replacements, and use `--insert-after <plugin>` or `--overlay-manifest <json>` for new active plugins. Overlay mirrored merges, not inactive merge-input fixes. Reports are `report.md` and `report.json` under `--out`, default `.scratch\stale-forwards`. Synthetic fixtures: `python -m unittest discover -s tools/upgrade -p test_stale_forwards.py`.
- Rebuild Dear Diary's custom-skill label fix before applying the manifest: `python tools\recreate\csf-ui\build.py --ffdec <ffdec.jar>`. The build reads the pinned Dear Diary 3.0 Extended UI menu from the selected instance and writes only build artifacts under `tools\recreate\csf-ui\dist`. The manifest installs its StatsMenu above Dear Diary without replacing the Wood and Paper assets.
- Write missing download `.meta` files from the 1.5.3 list's sources and report Wabbajack blockers: `python tools\reconstruct\write_metas.py` (report `.scratch\download_metas.md`); validate with `python tools\reconstruct\check_wj_meta.py`.
- Build every SKSE plugin: `plugins\build.cmd [--target <name>]` (configures, builds, installs to `plugins\dist\<plugin>\SKSE\Plugins`). Concurrent builds serialize with `flock plugins\.build.lock`.
- Check NG runtime-dependent base calls and upcasts before plugin builds: `python tools\re\ng_abi_lint.py [plugin-dir ...]` (exit 1 on a hit; use the suggested `As...()` accessor). Run the lint fixtures with `python tools\re\ng_abi_lint.py --self-test`; print the header-derived base/accessor list with `--list-bases`.
- Audit every Address Library pair, patch byte row and call-site table in `plugins\*\src`: `python tools\re\audit_ids.py [plugin-dir ...]` (exit 1 on a mismatch; run after any address change). AE-only `REL::ID` relocations require an `es-audit: ae-only <id>+<offset> calls <target-id>` annotation; the audit checks the call opcode and target in the 1.6.1170 image. Run its fixtures with `--self-test`.
- Map one 1.5.97 Address Library ID to 1.6.1170: `python tools\re\addrlib.py <seId>[+offset] ...`. Both tools read `.scratch\re`: local copies of both executables (the 1.6.1170 exe is the Steam 1.7.104 exe patched with Runtime Swapper's `0032_SkyrimSE.exe_forward.hdiff` via `hpatchz`) and the 1.6.1170 Address Library database `runtime1170\versionlib-1-6-1170-0.bin`.
- Build the 1.6.1170 Stock Game and cleaned masters from the Steam install: `python tools\upgrade\stock_game.py build --boaw <dir> --boaw-clean <dir> --out <dir> --cleaned <dir>` (the extracted Skyrim Runtime Swapper "Best of All Worlds" and "BoAW-Clean" packages, Nexus 189855; patches are applied once, never at launch).
- Assemble the closed Classic instance from the verified game and cleaned-master inputs, the original list's root extras, and `manifest.toml`: `python tools\upgrade\stock_game.py assemble --stock .scratch\stock-1170 --cleaned .scratch\cleaned-esms-1170`. It never installs editor payload from Steam or the original list, including CK64Fixes' WinHTTP proxy. Every root extra the manifest does not replace gets its exact 1.5.3 bytes, so the Ominous ENB 2.4 preset files are rebuilt from the original archive and the list's patches whenever ENB or another tool has rewritten them; only the ENB binary is 0.499. `ENB_PINS` in `stock_game.py` then writes the 0.499 features that 1.5.3's ENB 0.452 lacked (snow, water lighting and cloud shadows, terrain blending, dynamic cubemaps, and others) as off, and checks each pinned file against its recorded hash. It removes caches and other files the list never installed and keeps a Creation Kit that `creation_kit.py` deployed. It is safe to rerun.
- Deploy the Steam Creation Kit and pinned CKPE: `python tools\upgrade\creation_kit.py [--adapter N] [--gpu-preference 0|1|2]` (all lanes closed). The optional adapter index and Windows GPU preference (the curator's is 1, the integrated GPU) belong to the authoring machine; Windows keys the preference by `CreationKit.exe`'s absolute path, and `lane.py rename` and `swap` move it with the instance. The command preserves the game executable and masters, records editor files under `.scratch\facegen\editor-deployment`, and sets 2048 tint with NIF/DDS export enabled and TGA/automatic export disabled. The Creation Kit stays installed; `tools\wabbajack\compile.py` ignores every recorded editor file. Launch it as the MO2 executable `Creation Kit` (`ckpe_loader.exe`).
- Before launching CK for generation, hide existing loose target faces with `python tools\facegen\loose.py hide`. MO2 otherwise directs writes to their original mod instead of `overwrite`. After closing CK and MO2, restore them with `python tools\facegen\loose.py restore`. The hash-checked originals remain under `.scratch\facegen\hidden` until restoration; generated faces stay in `overwrite`. Chargen presets and the Player base record are excluded because CK does not export their FaceGen. The audit also excludes headless DefaultRace/invisible actors and zero-headpart males of specific mannequin or creature races whose defaults are empty or use fixed non-tint meshes. Preserve those excluded actors' shipped FaceGen providers. The player's face is built from the save at runtime.
- Package generated FaceGen with the lane closed: `python tools\facegen\package.py --prepare`, then `--open-cao` and press Run once in Cathedral Assets Optimizer, then `--verify` and `--install`. Archives stay under 1.96 GB and load through light-flagged empty plugins. Beasts and children stay loose. Then run `python tools\facegen\providers.py --apply`: a generated pair replaces another mod's loose FaceGen unless no generated pair exists or the loose face uses textures only its own mod ships, because loose files override archives.
- CKPE loads through `winhttp.dll` in the Stock Game root, and Skyrim 1.6.1170 also loads that file and `CKPE.dll`. The game ran normally with them loaded. The compiled list never contains them.
- Check that no repo file names a workstation path: `python tools\check_paths.py`.
- Rebuild the in-game test profile `Dev - Classic` after a plugin build: `python tools\dev\dev_profiles.py --classic` (MO2 closed). This builds it from the release profile plus DevBench and the dev window, enables development Papyrus logs, and imports missing release and `lanes\original` `Dev - Original` saves without overwriting existing dev saves. The 1.5.3 profiles `Dev - Original` and `Dev - Recreation` come from `ES_MO2=lanes/original python tools\dev\dev_profiles.py`. Both modes install the MO2 plugin `MO2\plugins\es_profile_logs.py` (source `tools\dev\mo2`; the compile ignores it): `Dev - *` profiles then write SKSE plugin logs, Crash Logger's `crash-*.log` and `Logs\Script\Papyrus.0.log` under `<profile>\logs` instead of `Documents\My Games\Skyrim Special Edition`, which the release profile and MO2-free games keep. SKSE's own `skse64.log` always stays in Documents, because SKSE opens it before usvfs hooks the game. Repo tools find a session's logs with `game_logs` in `tools\reconstruct\paths.py`; delete the plugin file to return to Documents.


### Classic archive and patch order

Close MO2, Skyrim, and DynDOLOD before changing Classic. Do not close a running session someone else started to free the instance.

1. Install the available source archives with `python tools\upgrade\apply.py`. This disables their 1.5.3 predecessors without deleting the originals.
2. Apply the plugin repairs with `python tools\fix\update_esm_collisions.py --apply`, then `python tools\fix\groupb.py --apply`. The Group B pass runs RoM, Serana, Soulmancer, and BeastHHBB in that order and threads the General Patch and Synthesis outputs between them. Without `--apply`, it stages and verifies under `.scratch\groupb\combined`; `--dry-run` also prints the installation plan without changing the lane. Replaced files are backed up under `.scratch\groupb\backup`.
   Run `python tools\fix\dyndolod_scripts.py`, then `python tools\fix\dyndolod_messages.py --apply`. The script repair restores Zulfardin's shipped Tribute vendor, which did not work in 1.5.3, and compiles OCW's shipped quest-dressing source with the Steam Creation Kit.
3. Regenerate behaviors, FaceGen, grass, and LOD only after those repaired plugins are installed. Generated outputs must reflect the final load order.
   After TexGen and DynDOLOD complete, close the lane and install their outputs with `python tools\upgrade\install_lod.py xLODGen TexGen DynDOLOD`.

`groupb.py` preserves its installed-original plugin inputs under `.scratch\groupb\combined\originals` before the first run. Keep that directory for repeatable rebuilds. The old mod folders remain read-only sources, not release providers. Do not compile or launch Classic between archive installation and the patch pass.

The Serana step keeps SDA 4.4.1's accepted features and thresholds. It repairs Bonds of Friendship's perk link in the General Patch and compiles the pinned Stage4 drain05 patch into `Elder Souls - Patches\Scripts\DLC1SeranaLevelingScript.pex`. No new plugin is added. Group B uses the selected instance from `tools\reconstruct\paths.py` and repairs broken preserved-original junctions after a lane rename before checking their pinned hashes.

Run `python tools\fix\groupb.py --audit-only` to audit every active plugin's typed references and master order without rebuilding. It writes `.scratch\groupb\combined\applied-references.json` and exits nonzero if any issue exists. The staged pass records the original issues separately and refuses to apply if the replacements introduce another issue; it does not repair unrelated existing references.

### Lanes

- Create an independent full copy with shared downloads: `python tools\dev\lane.py create <name> [--from MO2]`.
- Launch an instance with `python tools\dev\lane.py launch main --profile "Dev - Classic" --exe SKSE`; omit `--exe` to open only MO2. Use a lane name such as `original` for a lane. The command disables MO2's splash screen and refuses if any MO2 or Skyrim process is running, printing its path; a flat-lane game (`lanes\<lane>\Game\SkyrimSE.exe`, no MO2) does not block it.
- Wait on the game only through `python tools\dev\lane.py wait main [--for menu|loaded|ready] [--timeout S]` or `launch ... --wait [STATE]`, never an ad-hoc loop. It exits 0 when the state is reached, 2 on timeout, 3 within about two seconds of the game crashing or exiting, and 4 when Skyrim is alive but DevBench does not answer; on 3, read the crash log it prints.
- Close an instance with `python tools\dev\lane.py launch main --close`. It closes that instance's Skyrim first, using DevBench `qqq` after closing blocking menus, then `WM_CLOSE`, then timed termination. It then closes MO2 and answers MO2's exit dialog only after no Skyrim remains in that instance.
- Pass `--who <agent> --doing "<what the game shows>"` to every launch. `launch` writes one `HH:MM [instance] who: doing` line per running instance to `.scratch\ingame-status.txt`, and `--close` removes it, leaving `idle: no agent in game` when no game remains; do not edit the file by hand.
- Claim the game slot before launching and release it on close: `python tools\dev\lane.py claim main --who <agent> --wait` blocks until you are first in line and no game runs (every MO2 instance shares one slot; each flat lane has its own), `launch` refuses while another agent holds or waits for the slot, and `launch main --close --who <agent>` releases it (or `lane.py release main --who <agent>`). `lane.py queue` shows the queue, and the coordinator reorders it with `queue --front <agent>`; a claim with no heartbeat for 15 minutes whose game is gone falls only to `claim ... --force "<reason>"`, logged in `.scratch\game-queue.log`.
- Time-to-game: `launch`, `--close` and `wait` append each launch's phases (MO2, Skyrim, DevBench, main menu, loaded) to `.scratch\launch-timings.jsonl`, and DevBench rows that load through `Row.load_save` add each save load. Read them with `python tools\dev\lane.py timings [--last N]`; time a running game's save loads with `python tools\dev\load_probe.py <instance> --save <name> ...` from the main menu.
- Dev launch switches, off unless passed and reset by every launch: `--fast-load` lets loading screens run at up to 120 FPS without VSync through `SSEDisplayTweaks_custom.ini` in the dev window mod (MO2, `Dev - *` profiles only) or the lane's Game (flat); `--flat --no-enb` parks ENB's `d3d11.dll` in `lanes\<lane>\enb-off` and keeps ENB's frame limit through Display Tweaks. Neither changes release files; use them only for rows that do not judge visuals or loading-screen behavior.
- Run only one MO2 at a time, machine-wide. MO2 processes share one usvfs instance across lanes; starting a second MO2 crashed a running game. Lanes remain useful for parallel file work, builds, and Python tools. Do not close a game someone else is running to free the slot.
- Dev launches use the `Elder Souls Dev Window (dev)` mod's 1280x720 window (`WINDOW_SETTINGS` in `tools\dev\dev_profiles.py`) so the game never covers the curator's screen. Test other aspect ratios at small sizes (1920x540 for 32:9, 1280x800 for 16:10). Only the release profile and `Display Tweaks - ES Config` use the curator's 7680x2160; never change the dev window to match them.
- Game time is the bottleneck: one game runs at a time and every other in-game task waits on it. Before launching, finish every build, install, fixture and row plan offline. While holding the game, keep it doing test work: do code reading, disassembly and rebuilds with the game closed, or hand them to another agent. Wait on events (`lane.py wait`, DevBench conditions) instead of fixed sleeps, and hold a state only as long as the evidence needs. Batch rows into as few launches as possible, and close the session as soon as the rows are done.
- Live runs import `tools\dev\lane.py`, `flat.py`, `devbench_rows.py` and the runners at any moment. Change them in a `.scratch` copy, test it there, and replace each finished file with one write, so the module is never caught half-edited.
- Re-mirror a lane from its recorded source: `python tools\dev\lane.py sync <name>`. This discards the lane's changes. Sync refuses a lane marked `reference = true` in its `lane.toml` (`lanes\original`), a lane whose `role` (the list it holds: `classic`, or `original` for 1.5.3) or game runtime differs from its source's, and a lane that records no source; `--force "<reason>"` overrides the first two and logs the reason to `.scratch\lane-sync.log`.
- Exchange two closed instances by renaming their folders: `python tools\dev\lane.py swap <name> MO2`. Rename a closed lane with `python tools\dev\lane.py rename <old> <new>`. Both repoint every lane's recorded source and the GPU preferences of executables inside the moved folders. The lane that receives the old `MO2` records no source.
- Select a lane for repo tools with `ES_MO2=lanes/original`; in PowerShell, use `$env:ES_MO2='lanes/original'`. Unset it to return to `MO2`.
- Inspect lanes with `python tools\dev\lane.py list`; remove a closed lane with `python tools\dev\lane.py delete <name>`.
- Close MO2 and Skyrim only in a lane being synced, deleted, or swapped. The source can stay open during a copy.
- A flat lane runs a profile without MO2: `python tools\dev\lane.py deploy <name> --profile "Dev - Classic" [--port N] [--resolution WxH]` builds `lanes\<name>\Game` as hardlinks to MO2's winning files (copies for config text, `overwrite` and caches), the profile's plugin lists and INIs in `Profile`, and `manifest.tsv` listing each file's source mod. Every deploy writes the dev window settings into the lane's `SSEDisplayTweaks.ini` and `SkyrimPrefs.ini` at 1280x720, or at `--resolution` for that deploy only, whatever size MO2's copies were left at. Rerun `deploy <name>` (or `sync <name>`) after every apply; files the flat game wrote move to `written`. Verify with `python tools\dev\lane.py check <name>` (exit 1 on any path that is not MO2's winner, or a window that is not the deployed size). Launch with `lane.py launch <name> --flat [--wait menu]` and close with `launch <name> --flat --close`: while it runs, the lane owns `Documents\My Games\Skyrim Special Edition` INIs and `%LOCALAPPDATA%\Skyrim Special Edition` plugin lists (backed up in `lanes\<name>\documents-backup`, restored on close) and saves to `My Games\Skyrim Special Edition\ESFlat-<name>`. A flat game and an MO2 game run at the same time: MO2 games launched and reached the menu beside a running flat game. Starting both at the same moment is untested.

## Toolchain

Visual Studio Build Tools 2022 (MSVC 14.44), Windows SDK, CMake, Ninja, LLVM, vcpkg, .NET 8/9 SDK, Python 3.11+ with `xxhash`, `lz4`, `pefile`, `requests`, `capstone`, `numpy` and hdiffpatch.

## Glossary

- **Classic**: the 1.6.1170 checkpoint of the 1.5.3 list with identical mechanics.
- **Recreation**: a CommonLibSSE-NG reimplementation of a 1.5.97-only native plugin that has no same-mechanics build for 1.6.1170.
- **Dummy**: a header-only placeholder plugin that keeps MO2's load order intact until the real file exists.
