# Elder Souls agent guide

Elder Souls is a Soulsborne-flavoured Skyrim SE modlist, last released through Wabbajack as v1.5.3 (2021, runtime 1.5.97). Its downloads were lost; the instance was reconstructed from the original `.wabbajack` with `tools\reconstruct`. The current goal is **Elder Souls Classic**: the same list on runtime 1.6.1170 with no mechanics changes, compilable and installable through Wabbajack 4 as a checkpoint while a fuller overhaul is built separately.

## Layout

The repo root holds the gitignored instance, so every path derives from one root (`tools\reconstruct\paths.py`) and Wabbajack, which compiles only `MO2\`, never sees repo files. Machine-specific tool locations live in the gitignored `tools\local.toml` (template `tools\local.example.toml`); repo files never name a workstation path (`python tools\check_paths.py`).

| What | Where | Tracked |
|---|---|---|
| Player-facing install guide and release history | `README.md`, `CHANGELOG.md` | yes |
| Wabbajack listing assets (banner image) | `list\` | yes |
| Creation Kit reference guides | `docs\guides\creation-kit` | yes |
| Branch guides for agents | `docs\agents` | yes |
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
| Work tracking | GitHub issues on `jdsmith2816/eldersouls`; never Linear, for anything about this repo or its work | n/a |
| Machine-specific tool locations (Wabbajack 4 install) and the local wording list | `tools\local.toml` | no |

## Branch guides

Each line starts with the word that triggers it. Read the guide before you start that work.

- FaceGen: before generating or packaging faces, read [`docs\agents\facegen.md`](docs/agents/facegen.md).
- Landscape: before auditing terrain seams or tree clipping, or changing LAND records, read [`docs\agents\landscape.md`](docs/agents/landscape.md).
- Creation Kit: before deploying or launching the Creation Kit, read [`docs\agents\creation-kit.md`](docs/agents/creation-kit.md).
- Stock Game: before building or assembling `MO2\Stock Game`, read [`docs\agents\stock-game.md`](docs/agents/stock-game.md).
- Flat lane: before deploying, launching or closing a game that runs without MO2, read [`docs\agents\flat-lane.md`](docs/agents/flat-lane.md).
- Patch order: before changing Classic's mod list or plugins (`apply.py`, `groupb.py`, `stale_forwards.py`) or regenerating behaviors, grass or LOD, read [`docs\agents\patch-order.md`](docs/agents/patch-order.md). For LOD generation, also read [`docs\agents\lod-chain.md`](docs/agents/lod-chain.md).
- Reconstruction: before rebuilding or repairing the 1.5.3 reference or restoring the DS3 outputs, read [`docs\agents\reconstruction.md`](docs/agents/reconstruction.md).
- Native plugin: before building a plugin in `plugins\`, changing an Address Library ID or disassembling the game, read [`docs\agents\addrlib.md`](docs/agents/addrlib.md).
- Wabbajack: before compiling or test-installing the list, writing download metas or publishing release assets, read [`docs\agents\wabbajack.md`](docs/agents/wabbajack.md).
- Lane: before creating, syncing, swapping, renaming or deleting a lane, or timing a launch, read [`docs\agents\lanes.md`](docs/agents/lanes.md).
- Dev profile: before rebuilding a `Dev - *` profile or looking for a game session's logs, read [`docs\agents\dev-profiles.md`](docs/agents/dev-profiles.md).

## Boundaries

- Commit and push each verified unit as it lands, in its own logical commit. Do not let a day's work pile up uncommitted; the coordinating agent commits for its subagents.
- Record each curator decision as a comment on its issue in the turn it is made.
- Close MO2 in the instance you are editing, not in every lane; MO2 rewrites `modlist.txt`, `plugins.txt` and `loadorder.txt` when it exits. `.scratch\reconstruct\profile_backup` holds the 1.5.3 profile files.
- Never write Wabbajack logs or output inside `MO2\`; the compiler scans the whole instance. Use `Outputs\wabbajack output`.
- Never run a test install over the instance; install into `Validation\`.
- Header-only dummy plugins (listed in `.scratch\reconstruct\dummies.json`, `CNAM` "RECONSTRUCTION DUMMY") stand in for missing generated plugins and must never ship.
- `MO2\mods\DevBench (dev only)` is a test harness with an unauthenticated localhost server. Enable it only in the `Dev - *` profiles; never in `1. Elder Souls`, never in the list.
- Never publish the `.wabbajack` (no Wabbajack gallery listing, no public download) until the curator has stress-tested the list. Release assets the list downloads may be published.
- The repo is public. It never holds other authors' full files of any type (scripts, SWFs, meshes). Keep builders and patches against hash-pinned inputs, and build the outputs into `.scratch` or a build folder.
- Repo text and commit messages follow the local wording check (`tools\local.toml`; `python tools\check_paths.py` and the commit hooks enforce it). Describe content taken from a binary as "exported".
- A release ships a patched third-party script source only where the original mod or the Creation Kit archive shipped that source. A script recreated from a PEX ships as PEX only.
- Every fix to another author's mod gets an entry in `tools/upgrade/fixes.toml` in the same change; run `python tools/upgrade/fixes.py check`.
- Fix merged content (zMerge outputs such as Monsters Merged and New Equippables Merged) in a patch plugin that is an input to the merge and overrides the source plugins' FormIDs. The one exception is Monsters Merged's Mihail sources (`MM - *`): they are the curator's own edited copies, so fix them directly. Either way, apply the same change to the shipped merge through its `map.json`, so merged FormIDs stay stable. Never override a merged plugin from a separate plugin. The installed zMerge never reads `fidCache.json`: a remerge reproduces the numbering only while the source records and their order are unchanged, so compare the new `map.json` against the old one after any remerge.
- Before any `.scratch` purge, run `python tools\scratch_refs.py --check <folder>` and keep every folder it reports as referenced.
- Validate in proportion to risk. Read a dependency's changelog or a change's diff first, test only what the change touches, and give each claim one proof. Rerun or add review rounds only when a row fails.

## Mechanics rule

Classic changes no mechanics. For each 1.5.97-only native plugin, in order of preference:

1. A build of the same mod for 1.6.1170 (same author, or an official NG port of the same code).
2. A different mod, only when it is shown to reproduce the original behavior with the list's settings.
3. A recreation in `plugins\<name>` that reproduces the original and reads its original config.

Recreated: zxlice BackStab and Parry, zxlice hitStop, Simple Lock-On, Gameplay Tweaks (the six features the preset enables), Better Stealing, MiscFix, Stagger Direction Fix. Replaced: Enhanced Invisibility 1.4.2 (1.6.1170 option, `iUninterruptedActions = 1`, `iMakeUndetectable = 0`, rendering fixes off) for both Uninterrupted mods; EVLaS for DVLaSS (visual only).

Recreated DLLs and the list's own generated outputs are published as GitHub release assets. Other authors' files that Nexus no longer serves get manual-source metas. Re-host one only with its author's permission, listed in `tools\wabbajack\sources.py` and credited in `README.md`.

Versions: keep each 1.5.3 version unless the runtime forces a change. A forced upgrade takes the newest version that keeps 1.5.3 behavior and adds no masters and no Creation Club content. Tools (xEdit, DynDOLOD, Synthesis, the Creation Kit) use their latest versions.

Bugs: fix easy, safe bugs that 1.5.3 already had (scripted fixes, no gameplay redesign), not only Classic regressions.

## Runtime

- Target 1.6.1170. `MO2\Stock Game` holds real 1.6.1170 files, built from the current Steam install (1.7.104) with binary patches that Wabbajack ships as game-file patches, so installers need only a current Steam Skyrim and every tool reads the same files. 1.6.1170 leaves the fewest native plugins without a build.
- Use SKSE 2.2.8 for 1.6.1170, with matching scripts. Newer SKSE 2.3.1 targets 1.7.104.
- "Cleaned Vanilla ESMs" holds Quick Auto Clean output of the 1.6.1170 masters, produced by patch rather than by an xEdit run.
- USSEP stays at 4.2.4b (the 1.5.3 version) for Classic; moving to a current release is post-Classic work.

## Commands

- Check that no repo file names a workstation path or fails the local wording check: `python tools\check_paths.py`.
- Activate the tracked commit hooks once in each clone: `git config core.hooksPath tools/hooks`. The hooks check the commit message and the index that the commit selects, including the coordinating agent's private index.
- Select a lane for repo tools with `ES_MO2=lanes/original`; in PowerShell, use `$env:ES_MO2='lanes/original'`. Unset it to return to `MO2`.

### Game sessions

- Launch MO2 or one of its executables only with `python tools\dev\lane.py launch main [--profile "Dev - Classic"] [--exe SKSE]`. It starts MO2 through Explorer and a windowless VBScript, minimized and without activation. Never start MO2 as a child of your shell; that MO2 can fail to spawn virtual-file-system processes ("Cannot start ...: access denied").
- Launch an instance with `python tools\dev\lane.py launch main --profile "Dev - Classic" --exe SKSE`; omit `--exe` to open only MO2. Use a lane name such as `original` for a lane. The command disables MO2's splash screen and refuses if any MO2 or Skyrim process is running, printing its path; a flat-lane game (`lanes\<lane>\Game\SkyrimSE.exe`, no MO2) does not block it.
- Wait on the game only through `python tools\dev\lane.py wait main [--for menu|loaded|ready] [--timeout S]` or `launch ... --wait`, never an ad-hoc loop. It exits 0 when the state is reached, 2 on timeout, 3 when the game crashes or exits, and 4 when Skyrim is alive but DevBench does not answer. It allows process handoffs during the first 30 seconds after launch, then reports exits within about two seconds; on 3, read the crash log it prints.
- Close an instance with `python tools\dev\lane.py launch main --close`. It closes that instance's Skyrim first, using DevBench `qqq` after closing blocking menus, then `WM_CLOSE`, then timed termination. It then closes MO2 and answers MO2's exit dialog only after no Skyrim remains in that instance. If you swapped instance files, add `--who <agent> --keep-claim`, restore the files, then run `python tools\dev\lane.py release main --who <agent>`.
- Pass `--who <agent> --doing "<what the game shows>"` to every launch. `launch` writes one `HH:MM [instance] who: doing` line per running instance to `.scratch\ingame-status.txt`, and `--close` removes it, leaving `idle: no agent in game` when no game remains; do not edit the file by hand.
- Claim the game slot before launching and release it on close: `python tools\dev\lane.py claim main --who <agent> --wait` blocks until you are first in line and no game runs (every MO2 instance shares one slot; each flat lane has its own), `launch` refuses while another agent holds or waits for the slot, and `launch main --close --who <agent>` releases it (or `lane.py release main --who <agent>`). `lane.py queue` shows the queue, and the coordinator reorders it with `queue --front <agent>`; a claim with no heartbeat for 15 minutes whose game is gone falls only to `claim ... --force "<reason>"`, logged in `.scratch\game-queue.log`.
- `lane.py queue` flags a slot holder after more than five minutes of observed main-menu state with no loaded save. It reports an unanswered DevBench probe as unknown, not as idle. It also flags a loaded game `[IDLE: in game, no tool activity for N min]` after more than three minutes with an unchanged DevBench lastTaskFrame, while an unknown frame stays unknown and the warning does not close the game or release the claim.
- Dev launch switches are off unless passed, and every launch resets them. `--fast-load` lets loading screens run at up to 120 FPS without VSync through `SSEDisplayTweaks_custom.ini` in the dev window mod (MO2, `Dev - *` profiles only) or the lane's Game (flat). It changes no release file; use it only for rows that do not judge visuals or loading-screen behavior. The flat-lane guide covers `--flat --no-enb`.
- Run only one MO2 at a time, machine-wide. MO2 processes share one usvfs instance across lanes, and a second MO2 crashes a running game. Lanes remain useful for parallel file work, builds, and Python tools. Do not close a game someone else is running to free the slot.
- Dev launches use the `Elder Souls Dev Window (dev)` mod's 1280x720 window (`WINDOW_SETTINGS` in `tools\dev\dev_profiles.py`) so the game never covers the curator's screen. Test other aspect ratios at small sizes (1920x540 for 32:9, 1280x800 for 16:10). The release profile and `Display Tweaks - ES Config` ship 2560x1440 for CLI installs; Wabbajack's GUI replaces both with the player's primary monitor resolution. Never change the dev window to match them.
- Game time is the bottleneck: the MO2 slot and each flat lane's slot run one game each, and every other in-game task waits on them. Keep both the MO2 slot and the flat slot busy: whenever one frees, start the next ready rows in it, and split independent rows across the two. Claim a slot only when everything for the launch is ready: finish every build, install, fixture and row plan offline first, and never hold a slot through offline audits or analysis. While holding the game, keep it doing test work: do code reading, disassembly and rebuilds with the game closed, or hand them to another agent. Wait on events (`lane.py wait`, DevBench conditions) instead of fixed sleeps, and hold a state only as long as the evidence needs. Batch rows into as few launches as possible, and close and release the slot as soon as the rows are done.
- Live runs import `tools\dev\lane.py`, `flat.py`, `devbench_rows.py` and the runners at any moment. Change them in a `.scratch` copy, test it there, and replace each finished file with one write, so the module is never caught half-edited.
- Never call `PO3_SKSEFunctions.DumpAnimationVariables` in a game, through DevBench or otherwise. Papyrus Extender 6.5.2.1 on 1.6.1170 spins forever on a field that holds a pointer instead of a lock, and the main thread then waits on it, freezing the game.

## Toolchain

Visual Studio Build Tools 2022 (MSVC 14.44), Windows SDK, CMake, Ninja, LLVM, vcpkg, .NET 8/9 SDK, Python 3.11+ with `xxhash`, `lz4`, `pefile`, `requests`, `capstone`, `numpy` and hdiffpatch.

A second-vendor opinion runs through `python tools/dev/gemini.py "<question>" --file <path> ...` (Antigravity CLI `agy`, path in `tools/local.toml`, signed in once by the curator). It inlines the files, runs read-only from a fresh `.scratch/gemini` folder with no repository access, and defaults to `gemini-4-neon-high`, which found every known bug in a test on three historical plugin defects at about half the tokens and time of `gemini-4-neon-xhigh`; `--model gemini-4-hydrogen-low` suits small text jobs. The Gemini quota is included in the curator's plan and goes unused otherwise, so use it freely: run it over every native or Papyrus change before sending a commit unit, prefer a model that did not write the code, triage its findings against the code, and report which you acted on. Also use it as a first try on forensic questions other models refuse. `--model claude-opus-5-5-high` draws on the plan's separate Claude quota, which measured about eight times the weekly share per review of a Gemini call (about 3 percent of the week each); keep it for a second opinion on the riskiest native changes. It refuses to run if `agy`'s Use AI Credits setting is on, so calls never spend paid credits. Never pass harness or skill text in the prompt.

## Glossary

- **Classic**: the 1.6.1170 checkpoint of the 1.5.3 list with identical mechanics.
- **Recreation**: a CommonLibSSE-NG reimplementation of a 1.5.97-only native plugin that has no same-mechanics build for 1.6.1170.
- **Dummy**: a header-only placeholder plugin that keeps MO2's load order intact until the real file exists.
