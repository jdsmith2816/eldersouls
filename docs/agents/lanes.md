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

## Claim and inspect a game slot

Before launching, run `python tools\dev\lane.py claim <lane> --who <agent> --wait`. Launch with the same `--who`. A launch without your held claim fails, even when the queue is empty. `main`, `gt`, `original`, and every other MO2 instance share the MO2 slot. Each flat lane has its own slot.

If you swapped instance files, close with `python tools\dev\lane.py launch <lane> --close --who <agent> --keep-claim`, restore the files, then run `python tools\dev\lane.py release <lane> --who <agent>`. The close refreshes your heartbeat and keeps your claim; the existing stale-claim rules still apply.

`python tools\dev\lane.py queue` lists every running `SkyrimSE.exe` and `ModOrganizer.exe` from the process list. Each process has its lane, slot holder or `UNCLAIMED`, age, and observed menu state. Unreadable paths, process ages, and DevBench states remain unknown. Main-menu idle time requires more than five minutes of consecutive observations of the same PID and creation time. A loaded save, loading screen, unknown state, or restarted process resets that interval. The warning never revokes a claim. A loaded game whose DevBench lastTaskFrame is unchanged for more than three minutes of the same PID and creation time is flagged `[IDLE: in game, no tool activity for N min]`, while an unknown frame stays unknown and the warning does not close the game or release the claim.

A finite `claim` command normally exits before a later launch. Its exit does not abandon the claim. Without a proven driver identity, existing heartbeat rules apply. Refresh with `claim`; after 15 minutes without a heartbeat and with the holder's game and MO2 gone, a successor can use `claim ... --force "<reason>"`.

A long-lived driver can register its own PID with `claim ... --owner-pid <driver-pid>` or Python `claim(target, who, owner_pid=os.getpid())`. Never register the finite claim CLI or a temporary shell. The queue stores the PID and its creation time. A proven owner exit or PID reuse releases the claim on the next `claim`, `queue`, or `should-yield` operation, but never while its slot has a running process. Unreadable owners retain heartbeat rules. Repeated claims, launches, and yield checks preserve the registered owner unless a claim explicitly registers a replacement.

## Use idle game time

`claim <lane> --who <agent> --priority idle` grants the slot only when no normal claim holds or waits for that same slot. An idle claim therefore uses a slot that priority work leaves free, while the other slot runs priority work. Admission and this check use the same queue lock. Normal claims always precede idle waiters. `queue --front` cannot promote an idle waiter past a normal claim. `--force` does not apply to idle claims.

Run `python tools\dev\lane.py should-yield <lane> --who <agent>` at each reload or batch boundary. Standard output is one JSON array of the normal claimants for your slot. Exit 3 means an idle holder must close its own game and release at that boundary. Exit 0 prints `[]` and means keep the claim. A normal holder always receives exit 0. Exit 1 reports a missing held claim or another input error on standard error. Cleanup notices also use standard error.

The Python API is `should_yield(target: Path, who: str) -> list[str]`. It returns the same names and raises `ValueError` without your held claim. Both forms refresh your heartbeat. Neither form closes a game or releases your claim.

## Time a launch

Time-to-game: `launch`, `--close` and `wait` append each launch's phases (MO2, Skyrim, DevBench, main menu, loaded) to `.scratch\launch-timings.jsonl`, and DevBench rows that load through `Row.load_save` add each save load. Read them with `python tools\dev\lane.py timings [--last N]`; time a running game's save loads with `python tools\dev\load_probe.py <instance> --save <name> ...` from the main menu.

`wait` and `launch --wait` identify Skyrim by the instance's game executable path and a process creation time at or after its latest launch. They ignore pathless processes and older processes. During the first 30 seconds after launch, an early process exit does not end the wait: the next poll can find the replacement. After that window, exits still fail fast. `launch --close` uses the same identity checks and keeps MO2 open through the startup window so it can close a late Skyrim process before MO2.

Every launch writes `.scratch\launch-fingerprints\<session>.json` before starting MO2 or the flat game; its launch timing event includes the `fingerprint` path. The file records the instance, profile, slot holder, and SHA-256 hashes with provider paths for SKSE DLLs, enabled game plugins in load order, and the profile's three plugin lists. MO2 resolves file winners from enabled mod priority and overwrite; flat lanes hash deployed files. New flat deployments retain `modlist.txt`; older deployments record its absence. Fingerprint errors stay in the file and do not prevent launch; an unwritable fingerprint reports a warning instead.
