# Stock Game

Read this guide before you build or assemble `MO2\Stock Game`. `AGENTS.md` holds the rules that apply to every task.

## Build the game files

Build the 1.6.1170 Stock Game and cleaned masters from the Steam install: `python tools\upgrade\stock_game.py build --boaw <dir> --boaw-clean <dir> --out <dir> --cleaned <dir>` (the extracted Skyrim Runtime Swapper "Best of All Worlds" and "BoAW-Clean" packages, Nexus 189855; patches are applied once, never at launch).

## Assemble the instance

Copy any ENB preset edit that you want to keep out of the Stock Game root before you assemble. Assemble overwrites it.

Assemble the closed Classic instance from the verified game and cleaned-master inputs, the original list's root extras, and `manifest.toml`: `python tools\upgrade\stock_game.py assemble --stock .scratch\stock-1170 --cleaned .scratch\cleaned-esms-1170`. It is safe to rerun.

The command does the following:

- It never installs editor payload from Steam or the original list, including CK64Fixes' WinHTTP proxy.
- Every root extra the manifest does not replace gets its exact 1.5.3 bytes, so the Ominous ENB 2.4 preset files are rebuilt from the original archive and the list's patches whenever ENB or another tool has rewritten them; only the ENB binary is 0.499.
- `ENB_PINS` in `stock_game.py` then writes the 0.499 features that 1.5.3's ENB 0.452 lacked (snow, water lighting and cloud shadows, terrain blending, dynamic cubemaps, and others) as off, and checks each pinned file against its recorded hash.
- It removes caches and other files the list never installed and keeps a Creation Kit that `creation_kit.py` deployed.

## Update SKSE without rebuilding Stock Game

Keep the runtime at 1.6.1170. The manifest selects SKSE 2.2.8, the newest build for that runtime, for both the root binaries and `SKSE Scripts (1.6.1170)`.

Close the main instance's MO2 and Skyrim through `lane.py` before installation. Select only `SKSE Scripts (1.6.1170)`, Address Library and Papyrus Extender when applying this dependency update. A scoped `apply.py --only` does not install root entries. Stage the SKSE `[[root]]` entry with `tools.upgrade.apply.install_root` instead of running a full assembly.

Update `skse64_loader.exe` and `skse64_1_6_1170.dll` together. MO2's SKSE executable keeps the same loader path. Do not copy the 2.3.1 loader into this runtime.

Flat lanes can hard-link installed files. Never overwrite those files in place while another lane runs. Stage new files on the same volume and replace each destination atomically, so the running lane keeps its old file. Redeploy a flat lane only after its owner releases it.
