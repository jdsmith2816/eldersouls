"""Regenerate only the three approved non-Tamriel grass worlds in the LOD profile.

stage prepares NGIO's documented world allowlist and hides the accepted cache in
that profile. NGIO writes to the previously empty MO2 overwrite/Grass folder.
install checks the native success log, replaces only the allowed worlds atomically,
records old/new hashes, and updates the chain's accepted cache pins. restore returns
ENB and profile settings after an interrupted run without installing cache files.
"""
from __future__ import annotations

import argparse
from configparser import ConfigParser
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lod_chain as chain
from install_tools import apply, update_executables
from paths import game_logs

WORLDS = tuple(chain.SPEC["grass_worlds"])
WORLD_KEYS = frozenset(name.casefold() for name in WORLDS)
CONFIG_MOD = "(TEMP) Elder Souls - Grass Generation"
WINDOW_MOD = "Elder Souls Dev Window (dev)"
CACHE_MOD = "Elder Souls - Grass Cache"
INI = Path("SKSE/Plugins/GrassControl.ini")


def world(name: str) -> str:
    match = re.fullmatch(r"(.+)x-?\d+y-?\d+\.cgid", name, re.I)
    if not match:
        raise ValueError(f"Unexpected grass-cache filename: {name}")
    return match[1].casefold()


def hashes(folder: Path) -> dict:
    return {path.name: chain.digest(path) for path in sorted(folder.glob("*.cgid"))}


def stage() -> None:
    chain.closed()
    chain.require_clean_inputs()
    receipt = chain.run_receipt()
    state = chain.STATE
    if not (state / "texgen-verified.json").is_file():
        raise ValueError("Finish and verify TexGen before the targeted grass phase")
    if (state / "grass-prepared.json").exists() or (chain.GAME / "PrecacheGrass.txt").exists():
        raise ValueError("An earlier grass attempt exists; inspect it before restarting")
    cache = chain.MO2 / "mods" / CACHE_MOD / "Grass"
    if hashes(cache) != receipt["grass"]:
        raise ValueError("Accepted grass cache changed before targeted generation")
    backup = state / "grass-before"
    backup.mkdir(parents=True, exist_ok=True)
    for name, expected in receipt["grass"].items():
        if world(name) not in WORLD_KEYS:
            continue
        if not (backup / name).exists():
            shutil.copy2(cache / name, backup / name)
        if chain.digest(backup / name) != expected:
            raise ValueError(f"Pre-generation grass backup differs: {name}")
    profile = chain.MO2 / "profiles" / chain.PROFILE
    mods = chain.read_lines(profile / "modlist.txt")
    required = {"No Grass In Objects (1.6.1170)", WINDOW_MOD}
    for name in required:
        if not (chain.MO2 / "mods" / name).is_dir():
            raise ValueError(f"Required grass-generation mod missing: {name}")
    source = chain.MO2 / "mods/No Grass In Objects (1.6.1170)" / INI
    text, encoding = apply.read_text(source)
    for key, value in {"Only-pregenerate-world-spaces": ";".join(WORLDS),
                       "Only-load-from-cache": "false", "Updating-Cache": "true"}.items():
        text = apply.pin_section(text, ("GrassConfig", key), value, "ini")
    target = chain.MO2 / "mods" / CONFIG_MOD / INI
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding=encoding, newline="")
    (target.parents[2] / "meta.ini").write_text("[General]\nnotes=Generation profile only; never enable for gameplay\n")
    changes = {CACHE_MOD: False, WINDOW_MOD: True, CONFIG_MOD: True}
    mods = [line for line in mods if line[1:] != CONFIG_MOD]
    mods = [("+" if changes[line[1:]] else "-") + line[1:] if line[1:] in changes else line for line in mods]
    if not any(line[1:] == WINDOW_MOD for line in mods):
        mods.insert(1, "+" + WINDOW_MOD)
    mods.insert(1, "+" + CONFIG_MOD)
    chain.write_lines(profile / "modlist.txt", mods)
    for filename, pins in {"Skyrim.ini": {"General": {"bAlwaysActive": "1"}},
                           "SkyrimPrefs.ini": {"Display": {"bFull Screen": "0", "bBorderless": "0"}}}.items():
        path = profile / filename
        text, encoding = apply.read_text(path)
        for section, values in pins.items():
            for key, value in values.items():
                text = apply.pin_section(text, (section, key), value, "ini")
        path.write_text(text, encoding=encoding, newline="")
    backup = state / "grass-enb/d3d11.dll"
    entry = chain.GAME / "d3d11.dll"
    prepared = {"at": datetime.now().isoformat(), "profile": chain.generation_inputs(profile),
                "raw_profile": chain.profile_hashes(profile),
                "worlds": list(WORLDS), "ini_sha256": chain.digest(target),
                "enb_sha256": chain.digest(entry) if entry.exists() else None}
    chain.save(state / "grass-prepared.json", prepared)
    if entry.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        if backup.exists():
            raise ValueError("Grass ENB backup already exists")
        entry.replace(backup)
    update_executables([{"title": "LOD grass input audit", "binary": sys.executable,
        "arguments": f'"{Path(__file__).resolve()}" --state "{state}" probe',
        "working_directory": str(chain.ROOT)}], state / "tool-backup", False)
    print("Grass profile prepared. Run LOD grass input audit through MO2, close MO2 keeping the claim, then run arm and launch SKSE.")


def probe() -> None:
    chain.run_receipt()
    chain.require_clean_inputs()
    if chain.selected_profile(chain.MO2) != chain.PROFILE:
        raise ValueError("Run the grass probe through MO2 in Dev - LOD Generation")
    prepared = json.loads((chain.STATE / "grass-prepared.json").read_text())
    profile = chain.MO2 / "profiles" / chain.PROFILE
    if chain.generation_inputs(profile) != prepared["profile"]:
        raise ValueError("Grass profile changed after staging")
    mods = {line[1:] for line in chain.read_lines(profile / "modlist.txt") if line.startswith("+")}
    if CACHE_MOD in mods or CONFIG_MOD not in mods or WINDOW_MOD not in mods:
        raise ValueError("Grass profile must hide the accepted cache and enable the temporary config and dev window")
    if any(resource["mod"] in mods for resource in chain.SPEC["resources"]) or chain.TERRAIN_MOD in mods:
        raise ValueError("Terrain-only resources must be off for grass generation")
    try:
        with os.scandir(chain.GAME / "Data/Grass") as entries:
            old_cache = any(entry.name.casefold().endswith(".cgid")
                and chain.virtual_header(Path(entry.path)) is not None for entry in entries)
    except FileNotFoundError:
        old_cache = False
    if old_cache:
        raise ValueError("Accepted cache remains visible; it must be hidden during targeted generation")
    config = chain.GAME / "Data" / INI
    if chain.digest(config) != prepared["ini_sha256"]:
        raise ValueError("Virtual GrassControl.ini is not the targeted-generation configuration")
    ini = ConfigParser(interpolation=None)
    ini.read(config, encoding="utf-8-sig")
    if ini["GrassConfig"]["Only-pregenerate-world-spaces"].split(";") != list(WORLDS):
        raise ValueError("NGIO world allowlist does not match the three approved worlds")
    if (chain.GAME / "d3d11.dll").exists():
        raise ValueError("ENB entry DLL must remain outside Stock Game during grass generation")
    chain.save(chain.STATE / "grass-probe.json", {**prepared, "probed_at": datetime.now().isoformat()})
    print("Targeted grass input probe passed; no accepted CGIDs are visible to NGIO")


def arm() -> None:
    chain.closed()
    probe_data = json.loads((chain.STATE / "grass-probe.json").read_text())
    if chain.generation_inputs(chain.MO2 / "profiles" / chain.PROFILE) != probe_data["profile"]:
        raise ValueError("Grass profile changed after its VFS probe")
    marker = chain.GAME / "PrecacheGrass.txt"
    if marker.exists():
        raise ValueError("An existing precache marker requires investigation")
    marker.touch()
    print("PrecacheGrass.txt created; launch SKSE through the claimed generation profile")


def restore() -> None:
    chain.closed()
    prepared = json.loads((chain.STATE / "grass-prepared.json").read_text())
    entry, backup = chain.GAME / "d3d11.dll", chain.STATE / "grass-enb/d3d11.dll"
    if prepared["enb_sha256"]:
        if backup.exists():
            if entry.exists() or chain.digest(backup) != prepared["enb_sha256"]:
                raise ValueError("ENB restore would overwrite a file or use a changed backup")
            backup.replace(entry)
        elif not entry.exists() or chain.digest(entry) != prepared["enb_sha256"]:
            raise ValueError("Original ENB entry is missing")
    marker = chain.GAME / "PrecacheGrass.txt"
    if marker.exists():
        marker.unlink()
    profile = chain.MO2 / "profiles" / chain.PROFILE
    mods = chain.read_lines(profile / "modlist.txt")
    mods = ["-" + CONFIG_MOD if line[1:] == CONFIG_MOD else "+" + CACHE_MOD if line[1:] == CACHE_MOD else line for line in mods]
    chain.write_lines(profile / "modlist.txt", mods)
    print("Original ENB restored; temporary grass config disabled and accepted cache enabled in the generation profile")


def install(log: Path) -> None:
    chain.closed()
    receipt = chain.run_receipt()
    prepared = json.loads((chain.STATE / "grass-prepared.json").read_text())
    if chain.generation_inputs(chain.MO2 / "profiles" / chain.PROFILE) != prepared["profile"]:
        raise ValueError("Grass profile changed during generation")
    raw = log.read_text(encoding="utf-8-sig", errors="replace")
    if "NGIO-NG v" not in raw or log.stat().st_mtime < datetime.fromisoformat(prepared["at"]).timestamp():
        raise ValueError("Grass log does not belong to this generation attempt")
    text = raw.split("NGIO-NG v")[-1]
    visited = {name.casefold() for name in re.findall(r"Generating grass for ([^(\r\n]+)\(", text)}
    if visited != WORLD_KEYS or "Grass generation finished successfully!" not in text:
        raise ValueError(f"NGIO did not finish exactly the approved worlds: {sorted(visited)}")
    if (chain.GAME / "PrecacheGrass.txt").exists():
        raise ValueError("Grass precache marker remains; generation is not finished")
    output = chain.MO2 / "overwrite/Grass"
    files = list(output.glob("*.cgid"))
    if (not files or list(output.glob("*.fail")) or any(path.stat().st_size == 0 for path in files)
            or {world(path.name) for path in files} != WORLD_KEYS):
        raise ValueError("Generated grass files are empty, failed, or outside the approved worlds")
    cache = chain.MO2 / "mods" / CACHE_MOD / "Grass"
    before = hashes(cache)
    if before != receipt["grass"]:
        raise ValueError("Accepted grass cache changed while the targeted generator ran")
    selected = {name: value for name, value in before.items() if world(name) in visited}
    generated = hashes(output)
    backup = chain.STATE / "grass-before"
    backup.mkdir(parents=True, exist_ok=True)
    for name, expected in selected.items():
        if not (backup / name).exists():
            shutil.copy2(cache / name, backup / name)
        if chain.digest(backup / name) != expected:
            raise ValueError(f"Grass backup differs: {name}")
    replacement = {name: value for name, value in before.items() if name not in selected} | generated
    chain.save(chain.STATE / "grass-replacement-plan.json", {"worlds": list(WORLDS), "old": selected, "new": generated})
    for path in files:
        pending = cache / (path.name + ".partial")
        shutil.copy2(path, pending)
        if chain.digest(pending) != generated[path.name]:
            raise ValueError(f"Grass copy differs: {path.name}")
        pending.replace(cache / path.name)
    generated_names = {name.casefold() for name in generated}
    for name in (name for name in selected if name.casefold() not in generated_names):
        (cache / name).unlink()
    if hashes(cache) != replacement:
        raise ValueError("Installed grass cache differs from the scoped replacement")
    receipt["grass_before_targeted"] = before
    receipt["grass"] = replacement
    receipt["grass_regeneration"] = {"worlds": list(WORLDS), "old_files": len(selected),
                                      "new_files": len(generated), "other_files_unchanged": len(before) - len(selected)}
    chain.save(chain.STATE / "run.json", receipt)
    shutil.copy2(log, chain.STATE / "grass-complete.log")
    for path in files:
        path.unlink()
    restore()
    chain.require_clean_inputs()
    restored_enb = chain.GAME / "d3d11.dll"
    restored_sha256 = chain.digest(restored_enb) if restored_enb.exists() else None
    if (chain.GAME / "PrecacheGrass.txt").exists() or restored_sha256 != prepared["enb_sha256"]:
        raise ValueError("Grass cleanup incomplete: trigger remains or the ENB wrapper differs")
    chain.save(chain.STATE / "grass-verified.json", {**receipt["grass_regeneration"], "log_sha256": chain.digest(log),
                "old": selected, "new": generated, "at": datetime.now().isoformat(),
                "trigger_removed": True, "enb_restored_sha256": restored_sha256})
    print(json.dumps(receipt["grass_regeneration"], indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=chain.STATE)
    parser.add_argument("action", choices=("stage", "probe", "arm", "install", "restore"))
    parser.add_argument("--log", type=Path, default=game_logs(chain.MO2, chain.PROFILE) / "SKSE/NGIO-NG.log")
    args = parser.parse_args()
    chain.STATE = args.state.resolve()
    if args.action == "install":
        if not args.log:
            parser.error("install requires --log")
        install(args.log)
    elif args.action == "probe":
        chain.run_probe("grass", probe)
    else:
        {"stage": stage, "probe": probe, "arm": arm, "restore": restore}[args.action]()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(str(error)) from error
