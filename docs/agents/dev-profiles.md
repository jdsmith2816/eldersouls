# Dev profiles

Read this guide before you rebuild a `Dev - *` profile or look for a game session's logs. `AGENTS.md` holds the rules that apply to every task.

## Rebuild

Rebuild the in-game test profile `Dev - Classic` after a plugin build: `python tools\dev\dev_profiles.py --classic` (MO2 closed). This builds it from the release profile plus DevBench, the dev window and the VM watch, enables development Papyrus logs, and imports missing release and `lanes\original` `Dev - Original` saves without overwriting existing dev saves.

The 1.5.3 profiles `Dev - Original` and `Dev - Recreation` come from `ES_MO2=lanes/original python tools\dev\dev_profiles.py`.

## DevBench console commands

Write a reference in a console command as bare hex, `FF0014BC.setpos x 100`, never `0xFF0014BC.setpos`. The console rejects the `0x` form with `Script command "0xFF0014BC.setpos" not found.`, yet DevBench's `console` still returns `completed=true`. Pass `capture=true` and treat any returned line containing "not found", "error" or "invalid" as a failure. For a numeric reference, prefer the Papyrus call (`ObjectReference.SetPosition`) through DevBench's `papyrus` tool.

The mounted DevBench tool commands (`console`, `game`, `papyrus` and the rest run as session tools) talk to whichever game they were bound to, which can be the flat lane's while you hold the MO2 slot. Address your own game explicitly: send requests to the port that `lane.py launch` printed for your instance (MO2 `8921`, flat `8923`) and check the returned PID or `inspect` state against the game you launched before acting.

To test anything the player activates (doors, containers, pickpocketing, entry warnings), use real input, not Papyrus `Activate`: Papyrus activation skips the player's own pick path, so native activation hooks never see it, and it returns false on living NPCs. Face the target at about 70 units in first person; set the look pitch with the console `player.setangle x <degrees>`, since Papyrus `SetAngle` and DevBench mouse movement leave the camera pitch at zero; confirm the target with Papyrus `Game.GetCurrentCrosshairRef()`; then press the mapped Activate key (E, 0x12) through DevBench `input`. Stealing an item needs a double tap of Activate while sneaking.

Dev games must never take the curator's keyboard or mouse. Send DevBench `input` without `focusWindow:true`, and never use desktop takeover input (`computer` takeover clicks, raises, foreground activation) on a game window. Background keys and clicks reach the main menu. A background `input move` updates Cursor Menu at once, but the main menu's `_root._xmouse` and `_ymouse` change only when the next mouse button event is dispatched, so assert the click's result, not the cursor position before it. If a row truly needs foreground mouse input, ask the coordinating session first so the curator is warned before the window appears.

## Video with game audio

Record curator MP4s with `tools/dev/record.py`, not a video-only ffmpeg command.
Install Python's `windows-capture`, `psutil`, and `pycaw`, and put `ffmpeg`, `ffprobe`, and CMake on `PATH`.
The audio helper builds with Visual Studio 2022 Build Tools and Windows SDK 10.0.20348 or newer.
Build it before claiming a game slot:

```text
python tools/dev/record.py --build-helper
```

Claim and launch the lane through `lane.py`, then record its main menu:

```text
python tools/dev/lane.py claim flat --who <name> --wait
python tools/dev/lane.py launch flat --flat --who <name> --doing "main-menu video with game audio" --wait menu
python tools/dev/record.py menu-theme --seconds 10 --output-dir .scratch/captures
python tools/dev/lane.py launch flat --flat --close --who <name>
```

Use `--main` for MO2's Stock Game, or `--lane <name>` for another flat lane.
Pass `--width`, `--height`, and `--fps` when the capture differs from 1280x720 at 30 FPS.
The recorder checks the executable path before selecting the HWND and audio PID.
It restores the window with `SW_SHOWNOACTIVATE`; it never focuses it or sends input.

`tools/dev/process-audio` uses Windows' `ActivateAudioInterfaceAsync` with
`AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK` and `PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE`.
It captures the selected game and its descendants, not system-wide audio or another running game.
The helper writes temporary 48 kHz stereo PCM.
The recorder aligns the audio packet and WGC frame timestamps on the QPC clock, trims the audio to the first video frame, and muxes AAC.
Temporary audio and video files are removed after the capture.

Each successful MP4 has a JSON sidecar with the PID, executable, clock offset, and audio check.
The check requires one AAC stream, audio and video end times within 100 ms, and whole-clip mean audio above -55 dBFS.
An absent or silent stream fails the command; do not deliver that MP4.
Check an existing capture with:

```text
python tools/dev/record.py --check .scratch/captures/menu-theme.mp4
```

Dev profiles already set `[General] bAlwaysActive=1` in `Skyrim.ini` before startup.
This keeps the game active without focus, as described in the [Skyrim INI reference](https://stepmodifications.org/wiki/Guide:Skyrim_INI/General).
Keep it in the dev profile, not the release profile.
Do not enable a background-muting mod.
The recorder temporarily unmutes only the verified game's Windows audio session.
It restores the previous mute state as soon as frame capture stops, including on failure or interruption.
It records the previous mute state and session volume in the sidecar; it does not change that volume.
It does not change release INIs, system volume, or another process's audio settings.
DevBench's `capture` tool supplies still frames and PNG bursts, not audio-bearing MP4s.

## Debug Menu

`Debug Menu (dev only)` installs Sp0derm0n's [Debug Menu 4.0.2](https://www.nexusmods.com/skyrimspecialedition/mods/136456).
The manifest pins its archive and MCM Helper 1.5.0 for 1.6.1170.
Only `Dev - Debug Menu` enables them. `Dev - Classic`, other dev profiles, and the release profile do not.
`Debug Menu Harness (dev only)` overrides its DLL with the private [DebugMod fork](https://github.com/jdsmith2816/DebugMod).
The compiler excludes all three mods and rejects a release profile that enables them.

Build the private fork with CommonLibSSE-NG, then stage its DLL and compile its Papyrus declarations:

```text
python tools/dev/debug_menu.py stage --fork "<private checkout>"
python tools/upgrade/apply.py --only "MCM Helper (dev only)" --only "Debug Menu (dev only)" --only "Debug Menu Harness (dev only)"
python tools/dev/dev_profiles.py --debug-menu
```

The dedicated-profile command clones `Dev - Classic`'s files and enables the viewer's complete mod set and two ESL-flagged plugins.
It does not copy saves or logs and never writes the baseline profile.
The base viewer must remain enabled with the harness; it supplies the loose `Interface/DebugMenu.swf` and `Interface/DrawMenu.swf` files.
Finish installation and profile creation while MO2 is closed.
For a viewer run, deploy flat with `lane.py deploy flat --profile "Dev - Debug Menu"`.
After that run, restore its baseline with `lane.py deploy flat --profile "Dev - Classic"`.
The ordinary Classic rebuild never adds the viewer.

Use the claimed dev lane's DevBench port for background controls. No hotkey or open Debug Menu UI is needed:

```text
python tools/dev/debug_menu.py navmesh on --port <port>
python tools/dev/debug_menu.py navmesh on --ck --port <port>
python tools/dev/debug_menu.py boxes on --port <port>
python tools/dev/debug_menu.py collision on --ref 0x12345678 --port <port>
python tools/dev/debug_menu.py collision on --in-range --radius 1000 --port <port>
python tools/dev/debug_menu.py cell-borders on --quads --port <port>
python tools/dev/debug_menu.py off --port <port>
```

Navmesh defaults to runtime geometry, including navcut cuts. `--ck` shows the cached CK geometry instead.
Boxes show collision markers; add `--occlusion` for occlusion planes too.
Repeat `--ref` to draw collision geometry for several loaded references. Without either collision selector, the console-selected reference is used.
Each drawing command also accepts `off`. The final `off` command clears every drawing mode.

Python callers can import `navmesh`, `boxes`, `collision`, `cell_borders`, and `off` from `tools/dev/debug_menu.py`.
They invoke the fork's `DebugMenuHarness` Papyrus globals through DevBench.
The fork exposes the same commands through `RequestPluginAPI` version 2 and preserves version 1's UI methods.
Commands enqueue main-thread work; wait for subsequent game frames before capturing.
The `settings --data <dev Data folder>` command writes first-open MCM defaults only, not live draw state.
Hide HUDMenu through DevBench for review frames; hiding all menus with `tm` can also hide the viewer's Scaleform drawings.

## VM watch

`Dev - Classic` runs `plugins\vm-watch` from the mod `Elder Souls VM Watch (dev)`, which the rebuild copies from `plugins\dist\ElderSoulsVMWatch`; without that build the rebuild removes the mod. It looks for the writer behind the save crash in which an attached script's variable held two floats where its type belongs. The plugin never ships: the compile ignores the mod and refuses a release profile that enables it.

- Every two seconds it reads each attached script object's variables as the save's string pass does, under the VM's attached-script lock, which it releases every 256 table slots.
- A slot the save could not follow is logged in `ElderSoulsVMWatch.log` as a `candidate`, with the script, the form or alias it is attached to, the variable and the raw bytes. A candidate that reads the same 100 ms later is `CONFIRMED`: DevBench then carries a critical notice in every tool reply, and the plugin writes `vmwatch-<time>-hit.dmp` and, with 64 GB free, the full-memory `vmwatch-<time>-hit-full.dmp` to `.scratch\vm-watch\dumps`. A candidate that does not repeat is logged as `transient`.
- Read it through DevBench: `inspect` with `kind=vmwatch` returns pass counts, lock-hold times and hits; `action=scan` runs a pass now; `action=selftest` checks the walk against the table's own element count, plants the crash's value in a copy of a live object, and must find, report and dump it. The self-test dump stops the game for under a second.
- It reads 1.6.1170 offsets and stays off on any other runtime. Check them against the local image with `python plugins\vm-watch\verify_layout.py` after changing `src\Scan.h`, and run `plugins\build\vm-watch\vm-watch-test.exe` (target `vm-watch-test`) for the scan and dump tests.
- For a first-write capture, set `WriterBreakpoints=true` in the dev mod's `SKSE/Plugins/ElderSoulsVMWatch.ini` after rebuilding the profile. It defaults off. Three hardware registers cover one complete 24-byte trap-variable range; the fourth watches its object header. The constructor hook enrolls its own thread immediately, and a worker enrolls other and newly created threads every 10 ms. The four references from the retained corruption hits rotate. This samples objects and has a thread-enrollment gap; a clean run does not exclude another writer.
- The write log is `writer-<PID>.log` in `DumpDirectory`. It records the post-instruction address, module offsets, an unwind stack, registers, the watched bytes, and captured live code. Decode the instruction ending at that address before naming the writer. The VM variable assignment and cleanup functions are excluded. `writerHits` and `writerDropped` appear in the DevBench status; a nonzero dropped count means evidence was lost. Target `vm-watch-writer-test` checks all three watched words and a newly created hidden thread.
- For the water material lifetime watch, set `WaterWatch=true` in the same INI. It defaults off. `TESWaterNormals::Update` (1.6.1170 Address Library ID 32170) writes three scroll offsets, 24 bytes at `+0x100`, through `TESWaterNormals::waterMaterial`, a plain pointer to a `BSWaterShaderMaterial` that it holds no reference to. The watch records every water material's creation and destruction and checks the pointer before and after both calls of that update. `ElderSoulsVMWatch.log` then gets `water STALE WRITE` with the stack that freed the material, the bytes at the address before and after the game's write, and the water objects that keep the `TESWaterNormals` alive; `water DANGLING` when a material is freed while a `TESWaterNormals` points at it; `water REFLECTIONS DANGLING` when a registered `TESWaterReflections` points at a freed material, which is the same defect in the sibling pointer at `+0x40`; `water DIVERGED` when a water object draws with another material than its `TESWaterNormals` writes; `water ORPHANED` when a `TESWaterNormals` is still registered with one reference after a `RemoveWater` call; and `water LEFTOVER` when the game's reset disables the water system and leaves some registered. An info line names every water object that is destroyed while it still holds a `TESWaterNormals`, up to 2000 per session. Every water line carries the water clock, which the scroll offsets in a victim also encode (0.008 per clock unit on the first float for the list's default water). It changes nothing the game does and costs about 40 ns per update. The DevBench status carries the counts under `water`, and `action=waterselftest` frees a real material under a stand-in holder and must report it. Target `vm-watch-water-test` checks the lifetime rules on a block that is freed, reused and written.

## Menu camera

`plugins/menu-camera` builds `ElderSoulsMenuCamera.dll` for the post-Classic diorama prototypes.
The manifest installs it as `Elder Souls Menu Camera (dev)` and enables it only in `Dev - Menu Diorama Vista` and `Dev - Menu Diorama Bonfire`.
Build only the `menu-camera` target, install its output into `plugins/dist/ElderSoulsMenuCamera`, then run `python tools/upgrade/apply.py --only "Elder Souls Menu Camera (dev)"` with MO2 closed.
Private profile copies outside MO2 must enable the same mod explicitly.

The plugin hooks MistMenu's four calls to `UI3DSceneManager::SetCameraFOV` on 1.6.1170.
It preserves the vertical field of view at the 16:9 reference aspect and expands the horizontal field of view with the render aspect.
It preserves the near and far planes and leaves inventory, map, and world cameras alone.
The compiler excludes this mod and refuses a release profile that enables it.
It stays separate from the release UI DLL until the curator approves a diorama.

## Logs

Both modes install the MO2 plugin `MO2\plugins\es_profile_logs.py` (source `tools\dev\mo2`; the compile ignores it): `Dev - *` profiles then write SKSE plugin logs, Crash Logger's `crash-*.log` and `Logs\Script\Papyrus.0.log` under `<profile>\logs` instead of `Documents\My Games\Skyrim Special Edition`, which the release profile and MO2-free games keep.

SKSE's own `skse64.log` always stays in Documents, because SKSE opens it before usvfs hooks the game.

Repo tools find a session's logs with `game_logs` in `tools\reconstruct\paths.py`; delete the plugin file to return to Documents.

## Crash triage

Crash Logger names functions from the community PDB in `MO2/mods/Crash Logger - Skyrim PDBs`. That PDB labels Address Library IDs 104853 and 104854 as `BSLightingShaderMaterialLandscape::Ctor`. On 1.6.1170 the fault inside 104854 is `SkyrimSE.exe+144EF1A`.

Those IDs are the Papyrus VM return path. ID 104853 is `AttemptFunctionCall`. ID 104854 pops the returning frame. `SkyrimSE.exe+144EF1A` reads `Stack::top->previousFrame`. It does not construct a landscape material.

A crash in either ID is that return path. The retained hits came within seconds of `Game.QuitToMainMenu`, with a null `Stack::top` after a native returned. Do not change LAND records or landscape texture sets because of the PDB name.
