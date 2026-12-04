# Lanes

Read this guide before you create, sync, swap, rename or delete a lane, or time a launch. `AGENTS.md` holds the rules that apply to every game: the game-slot claim, launch, wait, close and game time.

Close MO2 and Skyrim only in a lane being synced, deleted, or swapped. The source can stay open during a copy.

## Create, inspect and delete

- Create an independent full copy with shared downloads: `python tools\dev\lane.py create <name> [--from MO2]`.
- Inspect lanes with `python tools\dev\lane.py list`; remove a closed lane with `python tools\dev\lane.py delete <name>`.

## Sync

Re-mirror a lane from its recorded source: `python tools\dev\lane.py sync <name>`. This discards the lane's changes. Sync refuses a lane marked `reference = true` in its `lane.toml` (`lanes\original`), a lane whose `role` (the list it holds: `classic`, or `original` for 1.5.3) or game runtime differs from its source's, and a lane that records no source; `--force "<reason>"` overrides the first two and logs the reason to `.scratch\lane-sync.log`.

## Swap and rename

Exchange two closed instances by renaming their folders: `python tools\dev\lane.py swap <name> MO2`. Rename a closed lane with `python tools\dev\lane.py rename <old> <new>`. Both repoint every lane's recorded source and the GPU preferences of executables inside the moved folders. Both also move the Creation Kit deployment records and original files under `.scratch\facegen\editor-deployment` with their instances. The lane that receives the old `MO2` records no source.

## Time a launch

Time-to-game: `launch`, `--close` and `wait` append each launch's phases (MO2, Skyrim, DevBench, main menu, loaded) to `.scratch\launch-timings.jsonl`, and DevBench rows that load through `Row.load_save` add each save load. Read them with `python tools\dev\lane.py timings [--last N]`; time a running game's save loads with `python tools\dev\load_probe.py <instance> --save <name> ...` from the main menu.
