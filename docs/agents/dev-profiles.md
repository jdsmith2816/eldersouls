# Dev profiles

Read this guide before you rebuild a `Dev - *` profile or look for a game session's logs. `AGENTS.md` holds the rules that apply to every task.

## Rebuild

Rebuild the in-game test profile `Dev - Classic` after a plugin build: `python tools\dev\dev_profiles.py --classic` (MO2 closed). This builds it from the release profile plus DevBench and the dev window, enables development Papyrus logs, and imports missing release and `lanes\original` `Dev - Original` saves without overwriting existing dev saves.

The 1.5.3 profiles `Dev - Original` and `Dev - Recreation` come from `ES_MO2=lanes/original python tools\dev\dev_profiles.py`.

## Logs

Both modes install the MO2 plugin `MO2\plugins\es_profile_logs.py` (source `tools\dev\mo2`; the compile ignores it): `Dev - *` profiles then write SKSE plugin logs, Crash Logger's `crash-*.log` and `Logs\Script\Papyrus.0.log` under `<profile>\logs` instead of `Documents\My Games\Skyrim Special Edition`, which the release profile and MO2-free games keep.

SKSE's own `skse64.log` always stays in Documents, because SKSE opens it before usvfs hooks the game.

Repo tools find a session's logs with `game_logs` in `tools\reconstruct\paths.py`; delete the plugin file to return to Documents.
