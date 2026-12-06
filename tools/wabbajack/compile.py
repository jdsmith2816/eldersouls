"""Prepare Classic compiler settings; compile only with --run and a closed instance.

ES_MO2 selects the instance through tools/reconstruct/paths.py. Outputs never
belong inside that instance. Default invocation only writes settings.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import zipfile
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import (DOWNLOADS, MO2, OUTPUTS, PROFILE_LOGS_PLUGIN, ROOT, SEVENZIP, WABBAJACK, WJ_CLI,
                   editor_deployment, instance_processes)

PROFILE = "1. Elder Souls"
DEV_MODS = ("DevBench (dev only)", "Elder Souls Dev Window (dev)", "Elder Souls VM Watch (dev)",
            "Elder Souls Recreations (dev)", "FaceGen - Authoring Loaders (do not ship)",
            "Debug Menu (dev only)", "Debug Menu Harness (dev only)", "MCM Helper (dev only)",
            "Elder Souls Menu Camera (dev)")
EDITOR_PREFIXES = ("creationkit", "creation kit", "ck64fixes", "ckpe", "winhttp.dll",
                   "vmm-x64.dll", "skyrim64_test.ini", "flowchartx64.dll", "p4com64.dll")
# Run-time leftovers in the game folder: ENB's shader cache, screenshots, editor crash logs.
GAME_LEFTOVERS = ("enbcache", "logs", "screenshot")
# Classic's own outputs are inlined rather than republished as a new archive for each repair.
AUTHORED_INLINE = (
    "Reliquary of Myth - Artifact Overhaul (1.6.1170)", "Elder Souls - Death",
    "Open Animation Replacer - ES Config", "Elder Souls - CFTO Missing Fragment",
    "Elder Souls - Creature Script Fixes", "Elder Souls - Dragon Disarm",
    "Elder Souls - Landscape Fixes", "Elder Souls - Monsters Fixes",
    "Elder Souls - MCM Configuration (Elder Souls - UI)",
    "Elder Souls - Relics of Hyrule Collision", "Elder Souls - Texture Path Fixes",
    "Elder Souls - Venom Sac Collision", "Elder Souls - Wintersun Collision",
)
# The list's changed merge outputs and outputs whose 1.5.3 hosted archives are gone.
INLINE_FILES = (
    "mods\\Monsters Merged\\Monsters Merged.esp", "mods\\NPC Retextures Merged\\NPC Retextures Merged.esp",
    "mods\\New Equippables Merged\\New Equippables Merged.esp", "mods\\Weathers Merged\\Weathers Merged.esp",
    "mods\\Elder Souls - ALLGUD Output\\AllGUD - Alternate Textures Patch.esp",
)


def inlined_folders(source: Path) -> list[str]:
    """Files 1.5.3 shipped inside its .wabbajack (other than mod meta.ini), plus Classic's own outputs.
    Exact paths keep any other unmatched file an error."""
    with zipfile.ZipFile(WABBAJACK) as archive:
        directives = json.loads(archive.read("modlist"))["Directives"]
    paths = {d["To"] for d in directives if d["$type"].startswith("InlineFile") and d["To"].startswith("mods\\")
             and not d["To"].casefold().endswith("\\meta.ini") and (source / d["To"]).is_file()}
    paths.update(f"mods\\{name}" for name in AUTHORED_INLINE if (source / "mods" / name).is_dir())
    paths.update(path for path in INLINE_FILES if (source / path).is_file())
    return sorted(paths)


def enabled_mods(source: Path) -> set[str]:
    profile = source / "profiles" / PROFILE
    if not (profile / "modlist.txt").is_file():
        raise ValueError(f"Missing release profile: {profile}")
    lines = (profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    return {line[1:] for line in lines if line.startswith("+")}


def archive_of(mod: Path) -> str:
    """The archive MO2 installed the mod from; empty for local builds."""
    meta = mod / "meta.ini"
    found = meta.is_file() and re.search(r"(?m)^installationFile=(.+?)\s*$",
                                         meta.read_text(encoding="utf-8", errors="replace"))
    return found[1] if found else ""


def settings_for(source: Path, downloads: Path, output: Path, version: str, inline: list[str] = ()) -> dict:
    enabled = enabled_mods(source)
    forbidden = enabled.intersection(DEV_MODS)
    if forbidden:
        raise ValueError(f"Release profile enables authoring mods: {sorted(forbidden)}")
    ignores = [f"mods\\{name}" for name in DEV_MODS]
    ignores += [f"profiles\\{p.name}" for p in (source / "profiles").iterdir()
                if p.is_dir() and p.name != PROFILE]
    ignores += ["Game Folder Files", "lane.toml", "tools", "dump_running_process.bat", str(PROFILE_LOGS_PLUGIN)]
    # The Creation Kit stays installed in Stock Game for authoring. Never ship it or old editor proxies.
    deployed = editor_deployment(source)
    ignores += ["Stock Game\\" + rel.replace("/", "\\") for rel in deployed]
    for base in (source / "Stock Game", source / "Stock Game" / "Data"):
        if base.is_dir():
            for path in base.iterdir():
                editor = path.name.casefold().startswith(EDITOR_PREFIXES)
                if editor and not deployed:
                    raise ValueError(f"Editor files present but no matching deployment record for {source}: {path}. "
                                     "Restore the instance's editor-deployment record before compiling.")
                if editor or (base.name == "Stock Game" and path.name.casefold().startswith(GAME_LEFTOVERS)):
                    ignores.append(str(path.relative_to(source)).replace("/", "\\"))
    # Locally built recreations ship their DLLs from release assets, not their debug symbols. Archive
    # mods' PDBs, including the game's own SkyrimSE.pdb, come from their archives and name crash-log frames.
    for name in enabled:
        mod = source / "mods" / name
        if mod.is_dir() and not archive_of(mod):
            ignores += [str(p.relative_to(source)).replace("/", "\\")
                        for p in mod.rglob("*.pdb")]
    return {
        "Source": str(source), "Downloads": str(downloads), "OutputFile": str(output),
        "Game": "SkyrimSpecialEdition", "OtherGames": [], "UseGamePaths": True,
        "UseTextureRecompression": False, "Profile": PROFILE, "AdditionalProfiles": [],
        "AlwaysEnabled": [], "Include": [], "NoMatchInclude": list(inline),
        "Ignore": sorted(set(ignores)), "Version": version,
        "ModListName": "Elder Souls Classic", "ModListAuthor": "jdsmith2816",
        "ModListDescription": "Elder Souls Classic for Skyrim Special Edition 1.6.1170.",
        "ModListWebsite": "https://github.com/jdsmith2816/eldersouls",
        "ModListReadme": "https://github.com/jdsmith2816/eldersouls/blob/main/README.md",
        "ModListImage": str(ROOT / "list" / "elder-souls.png"),
        "PublishUpdate": False, "AutoGenerateReport": False,
    }


def shipped_pdbs(settings: dict) -> dict[str, str]:
    """Path -> source archive for every PDB the compile ships. A PDB under NoMatchInclude would be
    inlined into the .wabbajack, so it is an error: every shipped PDB must come from an archive."""
    source = Path(settings["Source"])
    ignored = tuple(p.casefold() for p in settings["Ignore"])
    inline = tuple(p.casefold() for p in settings["NoMatchInclude"])
    shipped = {}
    for name in sorted(enabled_mods(source)):
        mod = source / "mods" / name
        for path in sorted(mod.rglob("*.pdb")) if mod.is_dir() else ():
            rel = str(path.relative_to(source)).replace("/", "\\")
            low = rel.casefold()
            if any(low == p or low.startswith(p + "\\") for p in ignored):
                continue
            if any(low == p or low.startswith(p + "\\") for p in inline):
                raise ValueError(f"PDB would be inlined: {rel}")
            shipped[rel] = archive_of(mod)
    return shipped


def verify_pdb_sources(source: Path, downloads: Path, shipped: dict[str, str]) -> None:
    """Each shipped PDB matches a file of the same size and CRC32 in its mod's downloaded archive."""
    entries: dict[str, set[tuple[str, str]]] = {}
    for rel, archive in shipped.items():
        if archive not in entries:
            if not (downloads / archive).is_file():
                raise ValueError(f"{rel}: archive {archive} is not in {downloads}")
            listing = subprocess.run([str(SEVENZIP), "l", "-slt", str(downloads / archive)], capture_output=True,
                                     text=True, errors="replace", check=True).stdout
            blocks = (dict(re.findall(r"(?m)^(\w+) = (.*?)\r?$", block)) for block in re.split(r"\r?\n\r?\n", listing))
            entries[archive] = {(b["Size"], b["CRC"].upper()) for b in blocks if b.get("CRC")}
        data = (source / rel).read_bytes()
        if (str(len(data)), f"{zlib.crc32(data):08X}") not in entries[archive]:
            raise ValueError(f"{rel} matches no file in {archive}")


def summarize(log: Path) -> dict:
    unresolved, diagnostics = [], []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.search(r"\s{5,}(.+?) - (No Match in Stack.*)$", line)
        if match:
            unresolved.append({"path": match[1].strip(), "reason": match[2]})
        elif any(word in line.casefold() for word in
                 ("could not be handled", "not allowed", "unable to resolve link", "exception", "critical")):
            diagnostics.append(line)
    unresolved = list({row["path"]: row for row in unresolved}.values())
    groups = Counter(str(Path(row["path"].replace("\\", "/")).parent) for row in unresolved)
    return {"log": str(log), "unresolved": unresolved,
            "by_directory": dict(groups.most_common()), "diagnostics": diagnostics}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", action="store_true", help="Run CLI after settings generation; default is settings only")
    ap.add_argument("--version", default="1.6.0.0")
    ap.add_argument("--output-dir", type=Path, default=OUTPUTS / "wabbajack output")
    ap.add_argument("--downloads", type=Path, default=DOWNLOADS)
    ap.add_argument("--summarize", type=Path, help="Summarize an existing compile log without compiling")
    args = ap.parse_args()
    out = args.output_dir.resolve()
    if out.is_relative_to(MO2) or args.downloads.resolve() == out:
        ap.error("Output must be outside the instance and separate from downloads")
    out.mkdir(parents=True, exist_ok=True)
    if args.summarize:
        summary = summarize(args.summarize)
    else:
        output = out / "eldersouls-classic.wabbajack"
        settings = settings_for(MO2, args.downloads.resolve(), output, args.version, inlined_folders(MO2))
        pdbs = shipped_pdbs(settings)
        verify_pdb_sources(MO2, args.downloads.resolve(), pdbs)
        print(f"PDBs shipped, each matched in its archive: {len(pdbs)}")
        settings_path = out / "eldersouls-classic.compiler_settings"
        settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        print(f"Settings: {settings_path}")
        if not args.run:
            return 0
        processes = instance_processes(MO2)
        if processes:
            ap.error(f"Instance must be closed: {processes}")
        if not WJ_CLI or not WJ_CLI.is_file():
            ap.error("Configure wabbajack in tools/local.toml")
        if not args.downloads.is_dir():
            ap.error(f"Missing downloads: {args.downloads}")
        log = out / f"compile-{datetime.now():%Y%m%d-%H%M%S-%f}.log"
        command = [str(WJ_CLI), "compile", "-i", str(settings_path), "-o", str(out)]
        print(subprocess.list2cmdline(command), flush=True)
        # Capture the full console log; WJ can also keep its own rolling log.
        with log.open("w", encoding="utf-8") as stream:
            result = subprocess.run(command, cwd=out, stdout=stream, stderr=subprocess.STDOUT)
        summary = summarize(log)
        summary["exit_code"] = result.returncode
        summary["output_exists"] = output.is_file()
    report = out / "unresolved.json"
    report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Unresolved files: {len(summary['unresolved'])}; diagnostics: {len(summary['diagnostics'])}; {report}")
    for folder, count in summary["by_directory"].items():
        print(f"  {count:6} {folder}")
    return summary.get("exit_code", 0)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
