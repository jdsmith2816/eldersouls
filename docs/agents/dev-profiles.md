# Dev profiles

Read this guide before you rebuild a `Dev - *` profile or look for a game session's logs. `AGENTS.md` holds the rules that apply to every task.

## Rebuild

Rebuild the in-game test profile `Dev - Classic` after a plugin build: `python tools\dev\dev_profiles.py --classic` (MO2 closed). This builds it from the release profile plus DevBench, the dev window and the VM watch, enables development Papyrus logs, and imports missing release and `lanes\original` `Dev - Original` saves without overwriting existing dev saves.

The 1.5.3 profiles `Dev - Original` and `Dev - Recreation` come from `ES_MO2=lanes/original python tools\dev\dev_profiles.py`.

## VM watch

`Dev - Classic` runs `plugins\vm-watch` from the mod `Elder Souls VM Watch (dev)`, which the rebuild copies from `plugins\dist\ElderSoulsVMWatch`; without that build the rebuild removes the mod. It looks for the writer behind the save crash in which an attached script's variable held two floats where its type belongs. The plugin never ships: the compile ignores the mod and refuses a release profile that enables it.

- Every two seconds it reads each attached script object's variables as the save's string pass does, under the VM's attached-script lock, which it releases every 256 table slots.
- A slot the save could not follow is logged in `ElderSoulsVMWatch.log` as a `candidate`, with the script, the form or alias it is attached to, the variable and the raw bytes. A candidate that reads the same 100 ms later is `CONFIRMED`: DevBench then carries a critical notice in every tool reply, and the plugin writes `vmwatch-<time>-hit.dmp` and, with 64 GB free, the full-memory `vmwatch-<time>-hit-full.dmp` to `.scratch\vm-watch\dumps`. A candidate that does not repeat is logged as `transient`.
- Read it through DevBench: `inspect` with `kind=vmwatch` returns pass counts, lock-hold times and hits; `action=scan` runs a pass now; `action=selftest` checks the walk against the table's own element count, plants the crash's value in a copy of a live object, and must find, report and dump it. The self-test dump stops the game for under a second.
- It reads 1.6.1170 offsets and stays off on any other runtime. Check them against the local image with `python plugins\vm-watch\verify_layout.py` after changing `src\Scan.h`, and run `plugins\build\vm-watch\vm-watch-test.exe` (target `vm-watch-test`) for the scan and dump tests.

## Logs

Both modes install the MO2 plugin `MO2\plugins\es_profile_logs.py` (source `tools\dev\mo2`; the compile ignores it): `Dev - *` profiles then write SKSE plugin logs, Crash Logger's `crash-*.log` and `Logs\Script\Papyrus.0.log` under `<profile>\logs` instead of `Documents\My Games\Skyrim Special Edition`, which the release profile and MO2-free games keep.

SKSE's own `skse64.log` always stays in Documents, because SKSE opens it before usvfs hooks the game.

Repo tools find a session's logs with `game_logs` in `tools\reconstruct\paths.py`; delete the plugin file to return to Documents.
