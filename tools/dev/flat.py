"""Flat game instances: a profile's MO2 virtual file tree deployed as a real install in a lane, run without MO2.

A flat lane holds `Game` (hardlinks to MO2's files, with copies of files a running game may rewrite),
`Profile` (the profile's plugin lists and INIs), `manifest.tsv` (every deployed file and the origin that won it)
and `written` (files a flat game created in `Game`, moved aside by the next deploy).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT, documents, instance_path  # noqa: E402
from dev_profiles import WINDOW_SETTINGS  # noqa: E402

LANES = ROOT / "lanes"
GAME = "Game"
DEVBENCH_CONFIG = Path(GAME, "Data/SKSE/Plugins/devbench/config.json")
DEVBENCH_FILES = {"data/skse/plugins/devbench/config.json"}
DISPLAY_TWEAKS = "data/skse/plugins/ssedisplaytweaks.ini"
# Files the lane writes instead of linking, and how check labels a correct one.
GENERATED = {**dict.fromkeys(DEVBENCH_FILES, "DevBench port copy"), DISPLAY_TWEAKS: "dev window copy"}
DEV_RESOLUTION = WINDOW_SETTINGS["Resolution"]
ENB = "d3d11.dll"
DISPLAY_TWEAKS_CUSTOM = "data/skse/plugins/ssedisplaytweaks_custom.ini"
# Files `lane.py launch` sets per launch (set_switches): deploy leaves them, check skips their switched state.
LAUNCH_FILES = {ENB, DISPLAY_TWEAKS_CUSTOM}
LOADING_UNCAPPED = {"LoadingScreenFramerateLimit": "120", "LoadingScreenFramerateLimitVSyncOff": "true"}
# Copy instead of hardlink: config and log text a plugin can rewrite in place, caches the game rewrites,
# and everything from overwrite (files a running game created). A hardlink would let the flat game
# write through to MO2's file, and both games write the same file at once.
COPY_SUFFIXES = frozenset({".ini", ".json", ".toml", ".txt", ".log", ".yaml", ".yml", ".xml", ".csv", ".cfg"})
COPY_DIRS = ("enbcache/", "data/shadercache/")
# DevBench publishes endpoint discovery after startup; only config.json is deployed with the lane's port.
RUNTIME_FILES = {"data/skse/plugins/devbench/runtime.json", "data/skse/plugins/devbench/mcp-bridge.json"}


def runtime_written(key: str) -> bool:
    """Output a running game writes into its own tree, not input that must match MO2's winning file."""
    return key in RUNTIME_FILES or key.endswith(".log") or key.startswith(COPY_DIRS)


def skipped_at_root(name: str) -> bool:
    """Game-root entries that are not game input: Data (from MO2's mapping), tooling output and screenshots."""
    name = name.casefold()
    return name in {"data", ".scratch"} or name.startswith("screenshot") and name.endswith(".png")


MY_GAMES = documents() / "My Games" / "Skyrim Special Edition"
LOCAL_GAME = Path(os.environ["LOCALAPPDATA"]) / "Skyrim Special Edition"
OWNED = {"Skyrim.ini": MY_GAMES, "SkyrimPrefs.ini": MY_GAMES, "SkyrimCustom.ini": MY_GAMES,
         "plugins.txt": LOCAL_GAME, "loadorder.txt": LOCAL_GAME}
SEEDED_SAVES = 3


# Known conflicts in Dev - Classic and the origin MO2 resolves each to.
SPOT_CHECKS = {
    "Data/Interface/hudmenu.swf": "Elder Souls - UI",
    "Data/Interface/Controls/PC/controlmap.txt": "Elder Souls - UI",
    "Data/Monsters Merged.esp": "Monsters Merged",
    "Data/Optional/Monsters Merged - Fixes.esp": "Elder Souls - Monsters Fixes",
    "Data/SKSE/Plugins/ElderSoulsDeath.dll": "Elder Souls - Death",
    "Data/Scripts/ESDeathEntry.pex": "Elder Souls - Death",
    "Data/Update.esm": "Cleaned Vanilla ESMs",
    "Data/SKSE/Plugins/ElderSoulsDevMultiInstance.dll": "Elder Souls Dev Window (dev)",
    "Data/SKSE/Plugins/devbench/config.json": "DevBench (dev only)",
}


@dataclass(frozen=True, slots=True)
class Item:
    rel: str  # Game-relative path as the winning origin spells it
    source: Path
    origin: str
    copy: bool


def is_flat(lane: Path) -> bool:
    return (lane / "lane.toml").is_file() and 'kind = "flat"' in (lane / "lane.toml").read_text(encoding="utf-8")


def walk(folder: Path, skip=lambda name: False):
    """(relative path with forward slashes, absolute path) for every file under folder, minus top-level skips."""
    stack = [(folder, "")]
    while stack:
        path, prefix = stack.pop()
        with os.scandir(path) as entries:
            for entry in entries:
                if prefix == "" and skip(entry.name):
                    continue
                rel = prefix + entry.name
                if entry.is_dir():
                    stack.append((Path(entry.path), rel + "/"))
                elif entry.is_file():
                    yield rel, Path(entry.path)


def data_origins(instance: Path, profile: str) -> list[tuple[str, Path]]:
    """MO2's Data mapping in ascending priority: the game's Data, each enabled regular mod, overwrite."""
    modlist = instance / "profiles" / profile / "modlist.txt"
    if not modlist.is_file():
        raise ValueError(f"Profile does not exist: {modlist.parent}")
    mods = instance_path(instance, "mod_directory", instance / "mods")
    game = instance_path(instance, "gamePath", instance / "Stock Game")
    origins = [("Stock Game", game / "Data")]
    for line in reversed(modlist.read_text(encoding="utf-8-sig").splitlines()):
        if line.startswith("+") and not line.endswith("_separator") and (mods / line[1:]).is_dir():
            origins.append((line[1:], mods / line[1:]))
    origins.append(("overwrite", instance_path(instance, "overwrite_directory", instance / "overwrite")))
    return origins


def plan(instance: Path, profile: str) -> dict[str, Item]:
    """Every file of the flat Game folder, keyed by its casefolded Game-relative path."""
    game = instance_path(instance, "gamePath", instance / "Stock Game")
    items = {}
    for rel, path in walk(game, skip=skipped_at_root):
        key = rel.casefold()
        items[key] = Item(rel, path, "Stock Game", Path(key).suffix in COPY_SUFFIXES or key.startswith(COPY_DIRS))
    for origin, folder in data_origins(instance, profile):
        for rel, path in walk(folder):
            key = "data/" + rel.casefold()
            items[key] = Item("Data/" + rel, path, origin, origin == "overwrite"
                              or Path(key).suffix in COPY_SUFFIXES or key.startswith(COPY_DIRS))
    folders = {parent for key in items for parent in Path(key).parents}
    clashes = sorted(key for key in items if Path(key) in folders)
    if clashes:
        raise ValueError(f"Paths that are a file in one origin and a folder in another: {clashes[:10]}")
    return items


def devbench_bytes(source: Path, port: int) -> bytes:
    settings = json.loads(source.read_text(encoding="utf-8-sig"))
    settings["port"] = port
    return (json.dumps(settings, indent=2) + "\n").encode()


def set_ini(text: bytes, values: dict[str, str], name: str) -> bytes:
    """Rewrite the one `key=` line of each key; a missing or repeated key is an error."""
    for key, value in values.items():
        text, count = re.subn(rb"(?im)^[ \t]*" + re.escape(key.encode()) + rb"[ \t]*=[^\r\n]*",
                              lambda _: f"{key}={value}".encode(), text)
        if count != 1:
            raise ValueError(f"{name}: expected one '{key}=' line, found {count}")
    return text


def generated(key: str, source: Path, port: int, resolution: str) -> bytes | None:
    """The deployed bytes of a GENERATED file: DevBench on the lane's port, Display Tweaks with the dev window
    settings at `resolution` (another agent may have left MO2's copy at any size); None for other files."""
    if key in DEVBENCH_FILES:
        return devbench_bytes(source, port)
    if key == DISPLAY_TWEAKS:
        return set_ini(source.read_bytes(), {**WINDOW_SETTINGS, "Resolution": resolution}, key)
    return None


def profile_ini(name: str, text: bytes, lane: Path, resolution: str) -> bytes:
    """The profile INI with saves redirected from MO2's virtual __MO_Saves to the lane's own save folder,
    and SkyrimPrefs.ini's window size set to `resolution`."""
    text = re.sub(rb"(?im)^([ \t]*sLocalSavePath[ \t]*=)[^\r\n]*", lambda m: m.group(1) + save_folder(lane).encode() + b"\\", text)
    if name.casefold() == "skyrimprefs.ini":
        width, height = resolution.split("x")
        text = set_ini(text, {"iSize W": width, "iSize H": height}, name)
    return text


def save_folder(lane: Path) -> str:
    return f"ESFlat-{lane.name}"


def deploy(lane: Path, instance: Path, profile: str, port: int, resolution: str) -> dict:
    """Converge lane\\Game, lane\\Profile and lane\\manifest.tsv on the profile's view. Returns counts."""
    started = time.perf_counter()
    items = plan(instance, profile)
    planned = time.perf_counter()
    game = lane / GAME
    game.mkdir(parents=True, exist_ok=True)
    existing = {rel.casefold(): path for rel, path in walk(game)}
    written = lane / "written" / datetime.now().strftime("%Y%m%d-%H%M%S")
    counts = dict.fromkeys(("linked", "copied", "unchanged", "moved aside"), 0)
    for key in existing.keys() - items.keys() - LAUNCH_FILES:
        destination = written / existing[key].relative_to(game)
        destination.parent.mkdir(parents=True, exist_ok=True)
        existing[key].rename(destination)
        counts["moved aside"] += 1
    for key, item in items.items():
        target = existing.get(key) or game / item.rel
        current = os.stat(target) if key in existing else None
        source = os.stat(item.source)
        content = generated(key, item.source, port, resolution)
        if content is not None:
            if current and current.st_nlink == 1 and target.read_bytes() == content:
                counts["unchanged"] += 1
                continue
        elif item.copy:
            if current and current.st_nlink == 1 and current.st_size == source.st_size \
                    and current.st_mtime_ns == source.st_mtime_ns:
                counts["unchanged"] += 1
                continue
        elif current and (current.st_ino, current.st_dev) == (source.st_ino, source.st_dev):
            counts["unchanged"] += 1
            continue
        if current:
            target.unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
        if content is not None:
            target.write_bytes(content)
        elif item.copy:
            shutil.copy2(item.source, target)
        else:
            os.link(item.source, target)
        counts["copied" if item.copy or content is not None else "linked"] += 1
    prune_empty(game)
    write_profile(lane, instance, profile, resolution)
    write_manifest(lane, instance, profile, port, items)
    counts.update(files=len(items), copies=sum(item.copy for item in items.values()),
                  copy_bytes=sum(item.source.stat().st_size for item in items.values() if item.copy),
                  plan_seconds=round(planned - started, 2), seconds=round(time.perf_counter() - started, 2))
    return counts


def prune_empty(folder: Path) -> None:
    for path, dirs, names in os.walk(folder, topdown=False):
        if not dirs and not names and Path(path) != folder:
            try:
                os.rmdir(path)
            except OSError:
                pass


def write_profile(lane: Path, instance: Path, profile: str, resolution: str) -> None:
    source = instance / "profiles" / profile
    target = lane / "Profile"
    target.mkdir(exist_ok=True)
    for name in (*OWNED, "modlist.txt"):
        data = (source / name).read_bytes()
        (target / name).write_bytes(profile_ini(name, data, lane, resolution) if name.casefold().endswith(".ini") else data)


def write_manifest(lane: Path, instance: Path, profile: str, port: int, items: dict[str, Item]) -> None:
    lines = [f"# instance\t{instance}", f"# profile\t{profile}", f"# devbench port\t{port}",
             f"# built\t{datetime.now(timezone.utc).isoformat()}", "path\torigin\tmode"]
    lines += [f"{item.rel}\t{item.origin}\t{'copy' if item.copy or key in GENERATED else 'link'}"
              for key, item in sorted(items.items())]
    pending = lane / "manifest.tsv.tmp"
    pending.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pending.replace(lane / "manifest.tsv")


def check(lane: Path, instance: Path, profile: str, port: int, resolution: str, spot: dict[str, str]) -> list[str]:
    """Verify lane\\Game against MO2's view, resolved independently of plan(): highest priority first,
    first provider wins. Returns failure lines; prints a summary and the spot checks."""
    modlist = (instance / "profiles" / profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    mods = instance_path(instance, "mod_directory", instance / "mods")
    stock = instance_path(instance, "gamePath", instance / "Stock Game")
    ordered = [("overwrite", instance_path(instance, "overwrite_directory", instance / "overwrite"))]
    ordered += [(line[1:], mods / line[1:]) for line in modlist
                if line[:1] == "+" and line[-10:] != "_separator" and (mods / line[1:]).is_dir()]
    ordered.append(("Stock Game", stock / "Data"))
    providers: dict[str, list[tuple[str, Path]]] = {}
    for name, folder in ordered:
        for dirpath, _, names in os.walk(folder):
            relative = Path(dirpath).relative_to(folder)
            for file in names:
                providers.setdefault(Path("Data", relative, file).as_posix().casefold(), []).append((name, Path(dirpath, file)))
    for dirpath, dirs, names in os.walk(stock):
        if Path(dirpath) == stock:
            dirs[:] = [d for d in dirs if not skipped_at_root(d)]
            names = [n for n in names if not skipped_at_root(n)]
        for file in names:
            providers.setdefault(Path(dirpath, file).relative_to(stock).as_posix().casefold(), []).append(("Stock Game", Path(dirpath, file)))
    game = lane / GAME
    deployed = {}
    for dirpath, _, names in os.walk(game):
        for file in names:
            deployed[Path(dirpath, file).relative_to(game).as_posix().casefold()] = Path(dirpath, file)
    runtime = {key for key in providers.keys() | deployed.keys() if runtime_written(key)}
    for key in runtime:
        providers.pop(key, None)
        deployed.pop(key, None)
    parked = (lane / "enb-off" / ENB).is_file()
    failures = [f"missing: {key}" for key in sorted(providers.keys() - deployed.keys())
                if not (key == ENB and parked or key == DISPLAY_TWEAKS_CUSTOM)]
    failures += [f"extra: {key}" for key in sorted(deployed.keys() - providers.keys() - {DISPLAY_TWEAKS_CUSTOM})]
    deployed.pop(DISPLAY_TWEAKS_CUSTOM, None)
    tally = dict.fromkeys(("hardlink to winner", "identical copy", *GENERATED.values()), 0)
    for key in sorted(providers.keys() & deployed.keys()):
        winner, source = providers[key][0]
        kind = classify(deployed[key], source, key, port, resolution)
        if kind in tally:
            tally[kind] += 1
        else:
            failures.append(f"not {winner}'s file: {key}")
    print(f"{len(providers):,} paths in MO2's view, {len(deployed):,} deployed; "
          + ", ".join(f"{count:,} {what}" for what, count in tally.items())
          + f"; {len(runtime):,} runtime-written files not compared; {len(failures)} failures")
    for path, expected in spot.items():
        chain = providers.get(path.casefold(), [])
        target = deployed.get(path.casefold())
        status = classify(target, chain[0][1], path.casefold(), port, resolution) if chain and target else "absent"
        ok = bool(chain) and chain[0][0] == expected and status in tally
        print(f"{'ok  ' if ok else 'FAIL'} {path}: deployed {status}; providers, highest first: "
              + " > ".join(name for name, _ in chain))
        if not ok:
            failures.append(f"spot check: {path} expected from {expected}")
    tweaks = deployed.get(DISPLAY_TWEAKS)
    tweaks_text = tweaks.read_text(encoding="utf-8", errors="replace") if tweaks else ""
    prefs = (lane / "Profile" / "SkyrimPrefs.ini").read_text(encoding="utf-8", errors="replace")
    window = {"Data/SKSE/Plugins/SSEDisplayTweaks.ini Resolution": ini_value(tweaks_text, "Resolution"),
              "Profile/SkyrimPrefs.ini iSize": f"{ini_value(prefs, 'iSize W')}x{ini_value(prefs, 'iSize H')}"}
    for what, value in window.items():
        print(f"{'ok  ' if value == resolution else 'FAIL'} window: {what} is {value}; lane resolution {resolution}")
        if value != resolution:
            failures.append(f"window: {what} is {value}, not {resolution}")
    return failures


def ini_value(text: str, key: str) -> str | None:
    match = re.search(rf"(?im)^[ \t]*{re.escape(key)}[ \t]*=[ \t]*([^\r\n]*?)[ \t]*\r?$", text)
    return match and match.group(1)


def classify(deployed: Path, source: Path, key: str, port: int, resolution: str) -> str:
    if key in GENERATED:
        return GENERATED[key] if deployed.read_bytes() == generated(key, source, port, resolution) else "different"
    mine, theirs = os.stat(deployed), os.stat(source)
    if (mine.st_ino, mine.st_dev) == (theirs.st_ino, theirs.st_dev):
        return "hardlink to winner"
    content = deployed.read_bytes()
    return "identical copy" if mine.st_size == theirs.st_size and content == source.read_bytes() else "different"


def display_overrides(frame_limit: str | None, fast_load: bool) -> str | None:
    """SSEDisplayTweaks_custom.ini text, which Display Tweaks applies over SSEDisplayTweaks.ini: `frame_limit` as the
    gameplay limit (ENB's, while ENB is parked) and uncapped loading screens (120, Display Tweaks' stated maximum)
    for `fast_load`. None keeps the list's settings."""
    render = ({"FramerateLimit": frame_limit} if frame_limit else {}) | (LOADING_UNCAPPED if fast_load else {})
    return "[Render]\n" + "".join(f"{key}={value}\n" for key, value in render.items()) if render else None


def enb_frame_limit(game: Path) -> str | None:
    """ENB's frame limit from enblocal.ini, or None when its limiter is off or the file is absent."""
    ini = game / "enblocal.ini"
    text = ini.read_text(encoding="utf-8", errors="replace") if ini.is_file() else ""
    return ini_value(text, "FPSLimit") if (ini_value(text, "EnableFPSLimit") or "").casefold() == "true" else None


def set_switches(lane: Path, enb: bool, fast_load: bool) -> None:
    """Converge the lane's dev launch switches before a launch. Without `enb`, ENB's d3d11.dll waits in
    lane\\enb-off and Display Tweaks takes over ENB's frame limit, so gameplay runs at the same rate."""
    game = lane / GAME
    live, parked = game / ENB, lane / "enb-off" / ENB
    if enb and not live.exists() and parked.exists():
        parked.replace(live)
    elif not enb and live.exists():
        parked.parent.mkdir(exist_ok=True)
        live.replace(parked)
    custom = game / DISPLAY_TWEAKS_CUSTOM
    custom.unlink(missing_ok=True)
    text = display_overrides(None if enb else enb_frame_limit(game), fast_load)
    if text:
        custom.parent.mkdir(parents=True, exist_ok=True)
        custom.write_text(text, encoding="utf-8")


def owner() -> Path | None:
    """The flat lane whose INIs and plugin lists are installed in Documents and %LOCALAPPDATA%."""
    owners = [state.parent for state in LANES.glob("*/documents.json")]
    if len(owners) > 1:
        raise ValueError(f"Several lanes claim Documents: {owners}")
    return owners[0] if owners else None


def own_documents(lane: Path) -> None:
    """Back up the real INIs and plugin lists once, then install the lane's. Idempotent per lane."""
    current = owner()
    if current not in {None, lane}:
        raise ValueError(f"{current.name} owns Documents; restore it first with `lane.py launch {current.name} --close`.")
    state = lane / "documents.json"
    if current is None:
        backup = lane / "documents-backup" / datetime.now().strftime("%Y%m%d-%H%M%S")
        backup.mkdir(parents=True)
        existed = {}
        for name, folder in OWNED.items():
            existed[name] = (folder / name).is_file()
            if existed[name]:
                shutil.copy2(folder / name, backup / name)
        state.write_text(json.dumps({"backup": str(backup), "existed": existed}, indent=2) + "\n", encoding="utf-8")
    for name, folder in OWNED.items():
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(lane / "Profile" / name, folder / name)
    saves = MY_GAMES / save_folder(lane)
    saves.mkdir(exist_ok=True)
    if not any(saves.glob("*.ess")):
        source = instance_saves(lane)
        for save in sorted(source.glob("*.ess"), key=lambda p: p.stat().st_mtime)[-SEEDED_SAVES:]:
            for part in (save, save.with_suffix(".skse")):
                if part.is_file():
                    shutil.copy2(part, saves / part.name)


def instance_saves(lane: Path) -> Path:
    header = dict(line[2:].split("\t", 1) for line in (lane / "manifest.tsv").read_text(encoding="utf-8").splitlines()[:4])
    return Path(header["instance"]) / "profiles" / header["profile"] / "saves"


def restore_documents(lane: Path) -> bool:
    """Put back what own_documents replaced. The backup folder stays. Returns whether anything was restored."""
    state = lane / "documents.json"
    if not state.is_file():
        return False
    data = json.loads(state.read_text(encoding="utf-8"))
    backup = Path(data["backup"])
    for name, folder in OWNED.items():
        if data["existed"][name]:
            shutil.copy2(backup / name, folder / name)
        else:
            (folder / name).unlink(missing_ok=True)
    state.unlink()
    print(f"Restored Documents INIs and plugin lists from {backup}.")
    return True
