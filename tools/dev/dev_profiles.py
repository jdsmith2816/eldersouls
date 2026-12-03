"""Build the two in-game test profiles from the release profile. Rerun after every plugin build.

- "Dev - Original": the release profile plus DevBench. The 1.5.97 originals load.
- "Dev - Recreation": the same, plus the mod "Elder Souls Recreations (dev)" at top priority
  holding plugins/dist. The three NetScriptFramework originals are disabled, as on 1.6.1170;
  their config files stay in place (Better Stealing's is copied into the dev mod).

Both profiles also get "Elder Souls Dev Window (dev)": the list's Display Tweaks config with a
small, unstretched, unlocked window, so the game can run behind other windows during tests.

The release profile is never written, and existing dev saves are kept. MO2 must be closed.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ROOT  # noqa: E402

RELEASE = MO2 / "profiles" / "1. Elder Souls"
DEVBENCH = "DevBench (dev only)"
DEV_MOD = "Elder Souls Recreations (dev)"
WINDOW_MOD = "Elder Souls Dev Window (dev)"
DISPLAY_TWEAKS = "Display Tweaks - ES Config/SKSE/Plugins/SSEDisplayTweaks.ini"
WINDOW_SETTINGS = {"BorderlessUpscale": "false", "Resolution": "1280x720", "LockCursor": "false"}
NSF_ORIGINALS = ("MiscFix", "Better Stealing", "Gameplay Tweaks")
NSF_CONFIGS = ("Better Stealing/NetScriptFramework/Plugins/BetterStealing.config.txt",)
DEV_META = "[General]\ngameName=SkyrimSE\nmodid=0\nversion=0\nnotes=Built by tools/dev/dev_profiles.py; never ship.\n"


def build_dev_mod() -> None:
    mod = MO2 / "mods" / DEV_MOD
    shutil.rmtree(mod, ignore_errors=True)
    for plugin in (ROOT / "plugins" / "dist").iterdir():
        shutil.copytree(plugin, mod, dirs_exist_ok=True)
    for rel in NSF_CONFIGS:
        dst = mod / Path(*Path(rel).parts[1:])
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(MO2 / "mods" / rel, dst)
    (mod / "meta.ini").write_text(DEV_META)


def build_window_mod() -> None:
    mod = MO2 / "mods" / WINDOW_MOD
    shutil.rmtree(mod, ignore_errors=True)
    dst = mod / Path(*Path(DISPLAY_TWEAKS).parts[1:])
    dst.parent.mkdir(parents=True)
    lines = []
    for line in (MO2 / "mods" / DISPLAY_TWEAKS).read_text(encoding="utf-8").splitlines():
        key = line.split("=", 1)[0].strip()
        lines.append(f"{key}={WINDOW_SETTINGS[key]}" if key in WINDOW_SETTINGS else line)
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (mod / "meta.ini").write_text(DEV_META)


def make_profile(name: str, recreation: bool) -> None:
    dst = MO2 / "profiles" / name
    if not (dst / "saves").is_dir():
        shutil.copytree(RELEASE / "saves", dst / "saves")
    for item in RELEASE.iterdir():
        if item.is_file() and ".20" not in item.name:
            shutil.copy2(item, dst / item.name)
    out = []
    for line in (RELEASE / "modlist.txt").read_text(encoding="utf-8").splitlines():
        mod = line[1:]
        if mod in (DEVBENCH, DEV_MOD, WINDOW_MOD):
            continue
        if recreation and mod in NSF_ORIGINALS:
            line = "-" + mod
        out.append(line)
    first_mod = next(i for i, l in enumerate(out) if not l.startswith("#"))
    out[first_mod:first_mod] = ["+" + DEVBENCH, "+" + WINDOW_MOD] + (["+" + DEV_MOD] if recreation else [])
    (dst / "modlist.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> None:
    build_dev_mod()
    build_window_mod()
    make_profile("Dev - Original", recreation=False)
    make_profile("Dev - Recreation", recreation=True)
    print(f"built {DEV_MOD} and profiles Dev - Original, Dev - Recreation")


if __name__ == "__main__":
    main()
