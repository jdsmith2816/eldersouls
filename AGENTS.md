# Elder Souls agent guide

Elder Souls is a Soulsborne-flavoured Skyrim SE modlist, last released through Wabbajack as v1.5.3 (2021, runtime 1.5.97). Its downloads were lost; the instance was reconstructed from the original `.wabbajack` with `tools\reconstruct`. The current goal is **Elder Souls Classic**: the same list on runtime 1.6.1170 with no mechanics changes, compilable and installable through Wabbajack 4 as a checkpoint while a fuller overhaul is built separately.

## Layout

The repo root holds the gitignored instance, so every path derives from one root (`tools\reconstruct\paths.py`) and Wabbajack, which compiles only `MO2\`, never sees repo files. Machine-specific tool locations live in the gitignored `tools\local.toml` (template `tools\local.example.toml`); repo files never name a workstation path (`python tools\check_paths.py`).

| What | Where | Tracked |
|---|---|---|
| Player-facing install guide and release history | `README.md`, `CHANGELOG.md` | yes |
| Wabbajack listing assets (banner image) | `list\` | yes |
| Creation Kit reference guides | `docs\guides\creation-kit` | yes |
| MO2 instance (portable, MO2 2.5.2, release profile `1. Elder Souls`) | `MO2\` | no |
| Archives the instance installs from | `MO2\downloads` | no |
| Game used by MO2 | `MO2\Stock Game` (copy of the 2021 1.5.97 install) | no |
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

- Close MO2 before editing the instance; MO2 rewrites `modlist.txt`, `plugins.txt` and `loadorder.txt` when it exits. `.scratch\reconstruct\profile_backup` holds the 1.5.3 profile files.
- Never write Wabbajack logs or output inside `MO2\`; the compiler scans the whole instance. Use `Outputs\wabbajack output`.
- Never run a test install over the instance; install into `Validation\`.
- Header-only dummy plugins (listed in `.scratch\reconstruct\dummies.json`, `CNAM` "RECONSTRUCTION DUMMY") stand in for missing generated plugins and must never ship.
- `MO2\mods\DevBench (dev only)` is a test harness with an unauthenticated localhost server. Enable it only in the `Dev - *` profiles; never in `1. Elder Souls`, never in the list.

## Mechanics rule

Classic changes no mechanics. For each 1.5.97-only native plugin, in order of preference:

1. A build of the same mod for 1.6.1170 (same author, or an official NG port of the same code).
2. A different mod, only when it is shown to reproduce the original behavior with the list's settings.
3. A recreation in `plugins\<name>` that reproduces the original and reads its original config.

Recreated: zxlice BackStab and Parry, zxlice hitStop, Simple Lock-On, Gameplay Tweaks (the six features the preset enables), Better Stealing, MiscFix, Stagger Direction Fix. Replaced: Enhanced Invisibility 1.4.2 (1.6.1170 option, `iUninterruptedActions = 1`, `iMakeUndetectable = 0`, rendering fixes off) for both Uninterrupted mods; EVLaS for DVLaSS (visual only).

Recreated DLLs and the list's own generated outputs are published as GitHub release assets. Other authors' files that Nexus no longer serves get manual-source metas and are not re-hosted.

## Runtime

- Target 1.6.1170. `MO2\Stock Game` holds real 1.6.1170 files, built from the current Steam install (1.7.104) with binary patches that Wabbajack ships as game-file patches, so installers need only a current Steam Skyrim and every tool reads the same files. 1.6.1170 leaves the fewest native plugins without a build.
- SKSE 2.2.6, not 2.2.8: newer loaders reject Address Library plugins built before 2025-05-26 that lack the format-5 flag.
- "Cleaned Vanilla ESMs" holds Quick Auto Clean output of the 1.6.1170 masters, produced by patch rather than by an xEdit run.
- USSEP moves to a 1.6.1130-era release (4.3.0a or later); the 61 plugins that master it, the zEdit merges and the Synthesis patch need rechecking.

## Commands

- Rebuild or repair the instance from archives: `python tools\reconstruct\install.py` (resumable; reports to `Outputs\reports`).
- Keep MO2's panes intact with placeholders: `python tools\reconstruct\placeholders.py`.
- Reapply English DS3 names after a DS3 reinstall: `python tools\reconstruct\fix_ds3_names.py`.
- Classify SKSE plugins by declared runtime: `python tools\reconstruct\skse_audit.py [FOLDER]`.
- Launch MO2 through Explorer: `explorer.exe "MO2\ModOrganizer.exe"` from the repo root. MO2 started directly from an agent shell cannot spawn virtual-file-system processes ("Cannot start ...: access denied"). With that MO2 running, start any of its executables from the shell: `MO2\ModOrganizer.exe "moshortcut://:<title>"` (titles without spaces, e.g. `Pandora`, `SKSE`).
- Regenerate behaviors: run the MO2 executable `Pandora`. It runs unattended with the patch selection in `MO2\mods\Elder Souls - Pandora Output\Pandora_Engine\ActiveMods.json` (recovered from the 1.5.3 Nemesis cache; `tools\reconstruct\data\behavior_patches.json`) and writes only to that mod.
- Apply Classic's mod list changes (installs, overlays, enables and disables in every profile): `python tools\upgrade\apply.py` (MO2 closed; reads `tools\upgrade\manifest.toml`).
- Write missing download `.meta` files from the 1.5.3 list's sources and report Wabbajack blockers: `python tools\reconstruct\write_metas.py` (report `.scratch\download_metas.md`); validate with `python tools\reconstruct\check_wj_meta.py`.
- Build every SKSE plugin: `plugins\build.cmd [--target <name>]` (configures, builds, installs to `plugins\dist\<plugin>\SKSE\Plugins`). Concurrent agents serialize with `flock plugins\.build.lock`.
- Check NG runtime-dependent base calls and upcasts before plugin builds: `python tools\re\ng_abi_lint.py [plugin-dir ...]` (exit 1 on a hit; use the suggested `As...()` accessor). Run the lint fixtures with `python tools\re\ng_abi_lint.py --self-test`; print the header-derived base/accessor list with `--list-bases`.
- Audit every Address Library pair, patch byte row and call-site table in `plugins\*\src`: `python tools\re\audit_ids.py [plugin-dir ...]` (exit 1 on a mismatch; run after any address change).
- Map one 1.5.97 Address Library ID to 1.6.1170: `python tools\re\addrlib.py <seId>[+offset] ...`. Both tools read `.scratch\re`: local copies of both executables (the 1.6.1170 exe is the Steam 1.7.104 exe patched with Runtime Swapper's `0032_SkyrimSE.exe_forward.hdiff` via `hpatchz`) and the 1.6.1170 Address Library database `runtime1170\versionlib-1-6-1170-0.bin`.
- Build the 1.6.1170 Stock Game and cleaned masters from the Steam install: `python tools\upgrade\stock_game.py --boaw <dir> --boaw-clean <dir> --out <dir> --cleaned <dir>` (the extracted Skyrim Runtime Swapper "Best of All Worlds" and "BoAW-Clean" packages, Nexus 189855; patches are applied once, never at launch).
- Check that no repo file names a workstation path: `python tools\check_paths.py`.
- Rebuild the in-game test profiles `Dev - Original` and `Dev - Recreation` after a plugin build: `python tools\dev\dev_profiles.py` (MO2 closed).

## Toolchain

Visual Studio Build Tools 2022 (MSVC 14.44), Windows SDK, CMake, Ninja, LLVM, vcpkg, .NET 8/9 SDK, Python 3.11+ with `xxhash`, `lz4`, `pefile`, `requests`, `capstone`, `numpy` and hdiffpatch.

## Glossary

- **Classic**: the 1.6.1170 checkpoint of the 1.5.3 list with identical mechanics.
- **Recreation**: a CommonLibSSE-NG reimplementation of a 1.5.97-only native plugin that has no same-mechanics build for 1.6.1170.
- **Dummy**: a header-only placeholder plugin that keeps MO2's load order intact until the real file exists.
