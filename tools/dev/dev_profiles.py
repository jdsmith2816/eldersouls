"""Build in-game test profiles from the selected instance's release profile.

- "Dev - Original": the release profile plus DevBench. The 1.5.97 originals load.
- "Dev - Recreation": the same, plus the mod "Elder Souls Recreations (dev)" at top priority
  holding plugins/dist. The three NetScriptFramework originals are disabled, as on 1.6.1170;
  their config files stay in place (Better Stealing's is copied into the dev mod).

--classic builds only "Dev - Classic": the release profile plus DevBench and the dev window,
without the aggregate recreation mod or changes to the release mod selection. When plugins/dist
holds a build of plugins/vm-watch, it also gets "Elder Souls VM Watch (dev)": that plugin, with
its dumps directed to .scratch/vm-watch/dumps. The watch reads 1.6.1170 only, so the 1.5.97
profiles never get it.

All profiles also get "Elder Souls Dev Window (dev)": the list's Display Tweaks config with a
small, unstretched, unlocked window.

All dev profiles set bAlwaysActive before startup so minimized games advance their engine timer.

Both modes also install the MO2 plugin tools/dev/mo2/es_profile_logs.py, which keeps the SKSE, Crash Logger and
Papyrus logs of `Dev - *` profiles in `<profile>/logs` instead of Documents.

The release profile is never written, and existing dev saves are kept. MO2 must be closed.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, PROFILE_LOGS_PLUGIN, ROOT, instance_processes  # noqa: E402

RELEASE = MO2 / "profiles" / "1. Elder Souls"
DEVBENCH = "DevBench (dev only)"
DEV_MOD = "Elder Souls Recreations (dev)"
WINDOW_MOD = "Elder Souls Dev Window (dev)"
WATCH_MOD = "Elder Souls VM Watch (dev)"
WATCH_DIST = "ElderSoulsVMWatch"
DEBUG_MODS = ("Debug Menu Harness (dev only)", "Debug Menu (dev only)", "MCM Helper (dev only)")
DISPLAY_TWEAKS = "Display Tweaks - ES Config/SKSE/Plugins/SSEDisplayTweaks.ini"
WINDOW_SETTINGS = {"BorderlessUpscale": "false", "Resolution": "1280x720", "LockCursor": "false"}
NSF_ORIGINALS = ("MiscFix", "Better Stealing", "Gameplay Tweaks")
NSF_CONFIGS = ("Better Stealing/NetScriptFramework/Plugins/BetterStealing.config.txt",)
DEV_META = "[General]\ngameName=SkyrimSE\nmodid=0\nversion=0\nnotes=Built by tools/dev/dev_profiles.py; never ship.\n"


def build_dev_mod() -> None:
    mod = MO2 / "mods" / DEV_MOD
    shutil.rmtree(mod, ignore_errors=True)
    for plugin in (ROOT / "plugins" / "dist").iterdir():
        if plugin.name not in (WATCH_DIST, "ElderSoulsMenuCamera"):
            shutil.copytree(plugin, mod, dirs_exist_ok=True)
    for rel in NSF_CONFIGS:
        dst = mod / Path(*Path(rel).parts[1:])
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(MO2 / "mods" / rel, dst)
    (mod / "meta.ini").write_text(DEV_META)


def build_watch_mod() -> bool:
    """Rebuild the watch mod from plugins/dist; without a build, remove it. Returns whether the mod exists."""
    mod = MO2 / "mods" / WATCH_MOD
    shutil.rmtree(mod, ignore_errors=True)
    dist = ROOT / "plugins" / "dist" / WATCH_DIST
    if not (dist / "SKSE/Plugins" / f"{WATCH_DIST}.dll").is_file():
        return False
    shutil.copytree(dist, mod)
    dumps = ROOT / ".scratch/vm-watch/dumps"
    dumps.mkdir(parents=True, exist_ok=True)
    (mod / "SKSE/Plugins" / f"{WATCH_DIST}.ini").write_text(f"[Watch]\nDumpDirectory={dumps}\n", encoding="utf-8")
    (mod / "meta.ini").write_text(DEV_META)
    return True


def build_window_mod() -> None:
    mod = MO2 / "mods" / WINDOW_MOD
    dst = mod / Path(*Path(DISPLAY_TWEAKS).parts[1:])
    dst.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for line in (MO2 / "mods" / DISPLAY_TWEAKS).read_text(encoding="utf-8").splitlines():
        key = line.split("=", 1)[0].strip()
        lines.append(f"{key}={WINDOW_SETTINGS[key]}" if key in WINDOW_SETTINGS else line)
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (mod / "meta.ini").write_text(DEV_META)


def install_log_plugin() -> None:
    source = (Path(__file__).resolve().parent / "mo2" / PROFILE_LOGS_PLUGIN.name).read_bytes()
    target = MO2 / PROFILE_LOGS_PLUGIN
    if not target.is_file() or target.read_bytes() != source:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source)


def make_profile(name: str, recreation: bool, classic: bool = False, watch: bool = False) -> None:
    dst = MO2 / "profiles" / name
    saves = dst / "saves"
    saves.mkdir(parents=True, exist_ok=True)
    origins = [RELEASE / "saves"]
    if classic:
        origins.append(ROOT / "lanes/original/profiles/Dev - Original/saves")
    for origin in origins:
        for source in origin.glob("*"):
            if source.is_file() and source.suffix.lower() in {".ess", ".skse"} and not (saves / source.name).exists():
                shutil.copy2(source, saves / source.name)
    for item in RELEASE.iterdir():
        if item.is_file() and ".20" not in item.name:
            shutil.copy2(item, dst / item.name)
    out = []
    for line in (RELEASE / "modlist.txt").read_text(encoding="utf-8-sig").splitlines():
        mod = line[1:]
        if mod in (DEVBENCH, DEV_MOD, WINDOW_MOD, WATCH_MOD, "Elder Souls Menu Camera (dev)", *DEBUG_MODS):
            continue
        if recreation and mod in NSF_ORIGINALS:
            line = "-" + mod
        out.append(line)
    first_mod = next(i for i, l in enumerate(out) if not l.startswith("#"))
    dev_mods = [DEVBENCH, WINDOW_MOD] + ([WATCH_MOD] if watch else []) + ([DEV_MOD] if recreation else [])
    out[first_mod:first_mod] = ["+" + mod for mod in dev_mods]
    (dst / "modlist.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    ini = dst / "Skyrim.ini"
    text = ini.read_text(encoding="utf-8-sig")
    general = re.search(r"(?ims)^\[General\][ \t]*(?:\n|\Z).*?(?=^\[|\Z)", text)
    if general is None:
        text += "\n[General]\nbAlwaysActive=1\n"
    else:
        section, replaced = re.subn(r"(?im)^bAlwaysActive[ \t]*=[^\r\n]*", "bAlwaysActive=1", general.group())
        if not replaced:
            header, _, rest = section.partition("\n")
            section = header + "\nbAlwaysActive=1\n" + rest
        text = text[:general.start()] + section + text[general.end():]
    if classic:
        text = re.sub(r"(?m)^(bEnableLogging|bEnableTrace|bLoadDebugInformation)[ \t]*=[ \t]*0[ \t]*$", r"\1=1", text)
    ini.write_text(text, encoding="utf-8")


def make_debug_profile() -> None:
    """Clone Classic's profile files without changing its mods, plugins, logs, or saves."""
    source = MO2 / "profiles/Dev - Classic"
    target = MO2 / "profiles/Dev - Debug Menu"
    required = {
        "Debug Menu (dev only)": ("Interface/DebugMenu.swf", "Interface/DrawMenu.swf", "DebugMenu.esp"),
        "Debug Menu Harness (dev only)": ("SKSE/Plugins/DebugMenu.dll", "Scripts/DebugMenuHarness.pex"),
        "MCM Helper (dev only)": ("SKSE/Plugins/MCMHelper.dll", "MCMHelper.esp"),
    }
    missing = [f"{mod}/{rel}" for mod, files in required.items() for rel in files
               if not (MO2 / "mods" / mod / rel).is_file()]
    if missing:
        raise ValueError("Install the complete Debug Menu mod set first: " + ", ".join(missing))
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if item.is_file() and ".20" not in item.name:
            shutil.copy2(item, target / item.name)
    path = target / "modlist.txt"
    lines = [line for line in path.read_text(encoding="utf-8-sig").splitlines() if line[1:] not in DEBUG_MODS]
    first = next(i for i, line in enumerate(lines) if not line.startswith("#"))
    lines[first:first] = ["+" + mod for mod in DEBUG_MODS]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for filename in ("plugins.txt", "loadorder.txt"):
        path = target / filename
        lines = [line for line in path.read_text(encoding="utf-8-sig").splitlines()
                 if line.lstrip("*").casefold() not in {"mcmhelper.esp", "debugmenu.esp"}]
        prefix = "*" if filename == "plugins.txt" else ""
        lines += [prefix + plugin for plugin in ("MCMHelper.esp", "DebugMenu.esp")]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--classic", action="store_true", help="build only Dev - Classic for the selected Classic instance")
    mode.add_argument("--debug-menu", action="store_true", help="clone Dev - Classic into the isolated Dev - Debug Menu profile")
    args = parser.parse_args()
    classic = args.classic
    if instance_processes(MO2):
        sys.exit(f"Close MO2 and Skyrim in {MO2} first.")
    if args.debug_menu:
        make_debug_profile()
        print(f"built isolated Dev - Debug Menu profile in {MO2}")
        return
    if not classic:
        build_dev_mod()
    build_window_mod()
    install_log_plugin()
    if classic:
        watch = build_watch_mod()
        make_profile("Dev - Classic", recreation=False, classic=True, watch=watch)
        print(f"built {WINDOW_MOD}{f', {WATCH_MOD}' if watch else ''} and profile Dev - Classic in {MO2}")
    else:
        make_profile("Dev - Original", recreation=False)
        make_profile("Dev - Recreation", recreation=True)
        print(f"built {DEV_MOD}, {WINDOW_MOD}, and profiles Dev - Original, Dev - Recreation in {MO2}")


if __name__ == "__main__":
    main()
