# Flat lane

Read this guide before you deploy, launch or close a game that runs without MO2. `AGENTS.md` holds the rules that apply to every game: the game-slot claim, wait, close, game time and live-tool edits. Each flat lane has its own game slot.

## Deploy

A flat lane runs a profile without MO2: `python tools\dev\lane.py deploy <name> --profile "Dev - Classic" [--port N] [--resolution WxH]` builds `lanes\<name>\Game` as hardlinks to MO2's winning files (copies for config text, `overwrite` and caches), the profile's plugin lists and INIs in `Profile`, and `manifest.tsv` listing each file's source mod.

- Every deploy writes the dev window settings into the lane's `SSEDisplayTweaks.ini` and `SkyrimPrefs.ini` at 1280x720, or at `--resolution` for that deploy only, whatever size MO2's copies were left at.
- Rerun `deploy <name>` (or `sync <name>`) after every apply; files the flat game wrote move to `written`.
- Verify with `python tools\dev\lane.py check <name>` (exit 1 on any path that is not MO2's winner, or a window that is not the deployed size).

## Launch and close

Launch with `lane.py launch <name> --flat [--wait menu]` and close with `launch <name> --flat --close`: while it runs, the lane owns `Documents\My Games\Skyrim Special Edition` INIs and `%LOCALAPPDATA%\Skyrim Special Edition` plugin lists (backed up in `lanes\<name>\documents-backup`, restored on close) and saves to `My Games\Skyrim Special Edition\ESFlat-<name>`.

A flat game and an MO2 game can run at the same time. Do not start both at the same moment; that case is untested.

## Launch without ENB

`--flat --no-enb` parks ENB's `d3d11.dll` in `lanes\<lane>\enb-off` and keeps ENB's frame limit through Display Tweaks. The switch is off unless passed, and every launch resets it. It changes no release file. Use it only for rows that do not judge visuals or loading-screen behavior.
