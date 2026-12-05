# Flat lane

Read this guide before you deploy, launch or close a game that runs without MO2. `AGENTS.md` holds the rules that apply to every game: the game-slot claim, wait, close, game time and live-tool edits. Each flat lane has its own game slot.

## Deploy

A flat lane runs a profile without MO2: `python tools\dev\lane.py deploy <name> --profile "Dev - Classic" [--port N] [--resolution WxH]` builds `lanes\<name>\Game` as hardlinks to MO2's winning files (copies for config text, `overwrite` and caches), the profile's plugin lists and INIs in `Profile`, and `manifest.tsv` listing each file's source mod.

- Every deploy writes the dev window settings into the lane's `SSEDisplayTweaks.ini` and `SkyrimPrefs.ini` at 1280x720, or at `--resolution` for that deploy only, whatever size MO2's copies were left at.
- Rerun `deploy <name>` (or `sync <name>`) after every apply; files the flat game wrote move to `written`.
- Verify with `python tools\dev\lane.py check <name>` (exit 1 on any path that is not MO2's winner, or a window that is not the deployed size).

## Launch and close

Launch with `lane.py launch <name> --flat [--wait menu]` and close with `launch <name> --flat --close`: while it runs, the lane owns `Documents\My Games\Skyrim Special Edition` INIs and `%LOCALAPPDATA%\Skyrim Special Edition` plugin lists (backed up in `lanes\<name>\documents-backup`, restored on close) and saves to `My Games\Skyrim Special Edition\ESFlat-<name>`.

A flat game and an MO2 game can run at the same time when they write their logs to different folders (see Logs). Do not start both at the same moment; that case is untested.

## Logs

A flat game writes its logs to `Documents\My Games\Skyrim Special Edition`. An MO2 game in a `Dev - *` profile writes them to `<profile>\logs` (see `dev-profiles.md`). `game_logs` in `tools\reconstruct\paths.py` returns the folder of a session.

- `launch` refuses a game whose logs would go to the folder of a running game: a flat game beside an MO2 game in another profile or in an instance without `plugins\es_profile_logs.py`, and the reverse. In a shared folder, both games truncate and write the same SKSE plugin logs.
- `skse64.log` is the exception: every game writes it in Documents. SKSE holds it against other writers, so a game that starts while another runs writes `skse64.log0`, up to `skse64.log4`. Never read `skse64.log` by name. `skse_log(<game folder>, <launch time>)` in `paths.py` returns the log whose plugin directory and start stamp match the game.

## Launch without ENB

`--flat --no-enb` parks ENB's `d3d11.dll` in `lanes\<lane>\enb-off` and keeps ENB's frame limit through Display Tweaks. The switch is off unless passed, and every launch resets it. It changes no release file. Use it only for rows that do not judge visuals or loading-screen behavior.
