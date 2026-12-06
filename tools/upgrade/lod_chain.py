"""Prepare and audit Classic's LOD chain. Never launches a generator.

inventory is read-only. Other commands require the closed MO2 slot, except probe,
which MUST run through MO2's 'LOD input audit' executable immediately before each tool.
See docs/agents/lod-chain.md. Run clean only after the coordinator authorizes deletion.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import GAME, MO2, ROOT, selected_profile

sys.path.insert(0, str(ROOT / "tools/dev"))
from lane import slot_processes

PROFILE = "Dev - LOD Generation"
RELEASE = "1. Elder Souls"
OUTPUT_MOD = "Elder Souls - LOD Output"
TERRAIN_MOD = "xLODGEN - SSE Terrain Tamriel"
TERRAIN_PLUGIN = "SSE-Terrain-Tamriel.esm"
GENERATED = {"dyndolod.esm", "occlusion.esp", "dyndolod.esp", *(
    f"dyndolod{suffix}.esp" for suffix in ("0", "00", "01", "012", "0123", "01234", "012345"))}
FILES = ("modlist.txt", "plugins.txt", "loadorder.txt")
PHASES = ("terrain", "texgen", "dyndolod")
OUTPUTS = ROOT / "Outputs" / "LOD"
STATE = ROOT / ".scratch" / "lod-chain"
SPEC = json.loads(Path(__file__).with_name("lod_inputs.json").read_text(encoding="utf-8"))


def generated(name: str) -> bool:
    return name.casefold() in GENERATED or bool(re.fullmatch(r"elder souls - lod[0-9]{3}\.esp", name, re.I))


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8-sig").splitlines()


def write_lines(path: Path, lines: list[str]) -> None:
    pending = path.with_name(path.name + ".tmp")
    pending.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    pending.replace(path)


def profile_hashes(profile: Path) -> dict:
    return {name: digest(profile / name) for name in FILES}


def generation_inputs(profile: Path) -> dict[str, list[str]]:
    plugins = [line for line in read_lines(profile / "plugins.txt") if line.startswith("*")]
    loaded = {line[1:].casefold() for line in plugins}
    loaded.update(name.casefold() for name in (
        "Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"))
    return {"modlist.txt": [line for line in read_lines(profile / "modlist.txt") if line.startswith("+")],
            "plugins.txt": plugins,
            "loadorder.txt": [line for line in read_lines(profile / "loadorder.txt") if line.casefold() in loaded]}


def run_probe(phase: str, check: Callable[[], None]) -> None:
    try:
        check()
    except Exception as error:
        save(STATE / f"{phase}-probe-error.json", {"at": datetime.now().isoformat(),
             "type": type(error).__name__, "error": str(error)})
        raise


def virtual_header(path: Path) -> bytes | None:
    try:
        with path.open("rb") as stream:
            return stream.read(4)
    except FileNotFoundError:
        return None


def input_hazards() -> dict:
    overwrite = MO2 / "overwrite"
    leftovers = []
    prefixes = ("meshes/terrain/", "meshes/lod/", "meshes/dyndolod/", "textures/terrain/",
                "textures/lod/", "textures/dyndolod/", "skse/plugins/dyndolod_data/", "lodsettings/", "grass/")
    for path in overwrite.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(overwrite).as_posix()
        if (rel.casefold().startswith(prefixes) or "billboard" in rel.casefold()
                or path.suffix.casefold() in (".bto", ".btr", ".btt") or generated(path.name)):
            leftovers.append({"path": rel, "bytes": path.stat().st_size})
    ccc = GAME / "Skyrim.ccc"
    listed = [line.strip() for line in read_lines(ccc) if line.strip() and not line.startswith("#")] if ccc.exists() else []
    return {"overwrite_lod": sorted(leftovers, key=lambda row: row["path"].casefold()),
            "skyrim_ccc_exists": ccc.exists(),
            "automatic_masters": [name for name in listed if (GAME / "Data" / name).is_file()]}


def require_clean_inputs() -> dict:
    report = input_hazards()
    if report["overwrite_lod"] or report["automatic_masters"]:
        save(STATE / "input-hazards.json", report)
        raise ValueError(f"Unreviewed overwrite LOD or automatic masters; inspect {STATE / 'input-hazards.json'}")
    return report


def resource_winners(profile: Path) -> dict:
    mods = [line[1:] for line in read_lines(profile / "modlist.txt") if line.startswith("+")]
    paths = {rel.casefold() for resource in SPEC["resources"] for rel in resource["files"]}
    result = {}
    for rel in sorted(paths):
        provider = next((name for name in mods if (MO2 / "mods" / name / rel).is_file()), None)
        if provider is None:
            raise ValueError(f"Missing loose terrain generation resource: {rel}")
        result[rel] = {"mod": provider, "sha256": digest(MO2 / "mods" / provider / rel)}
    return result


def closed() -> None:
    if slot_processes(MO2):
        raise ValueError("Close MO2 and Skyrim through lane.py; never close another agent's session")
    query = ("$ErrorActionPreference='Stop'; @(Get-CimInstance Win32_Process | "
             "Where-Object { $_.Name -match '^(DynDOLOD|TexGen|xLODGen|SSELODGen|LODGen).*\\.exe$' } | "
             "Select-Object Name,ProcessId) | ConvertTo-Json -Compress")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
                            capture_output=True, text=True, check=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if json.loads(result.stdout.strip() or "[]"):
        raise ValueError("Close the LOD generators before changing their inputs")


def deletion_targets() -> list[Path]:
    return [OUTPUTS / name for name in ("xLODGen", "TexGen", "DynDOLOD", "xLODGen-tamriel-before", "BSA")
            ] + [MO2 / "mods" / OUTPUT_MOD]


def inventory() -> dict:
    rows = []
    for folder in deletion_targets():
        files = [p for p in folder.rglob("*") if p.is_file()] if folder.exists() else []
        rows.append({"path": str(folder.relative_to(ROOT)), "files": len(files),
                     "bytes": sum(p.stat().st_size for p in files),
                     "plugins": [p.name for p in files if p.suffix.lower() in (".esm", ".esp", ".esl")]})
    return {"delete": rows, "preserve": str(MO2 / "mods" / "Elder Souls - Grass Cache"), **input_hazards()}


def clean() -> None:
    closed()
    require_clean_inputs()
    if (STATE / "run.json").exists():
        raise ValueError("Existing run receipt; use a new --state directory for another complete rebuild")
    report = inventory()
    # Refuse junctions before deleting anything. Only these fixed output roots are in scope.
    for folder in deletion_targets():
        if folder.exists() and (folder.is_symlink() or folder.resolve() != folder.absolute()):
            raise ValueError(f"Output is redirected; inspect before deletion: {folder}")
        for child in folder.rglob("*") if folder.exists() else ():
            if child.is_symlink() or child.resolve() != child.absolute():
                raise ValueError(f"Output contains a link: {child}")
    grass = MO2 / "mods" / "Elder Souls - Grass Cache" / "Grass"
    if not any(grass.glob("*.cgid")):
        raise ValueError("The accepted grass cache is missing")
    grass_hashes = {p.name: digest(p) for p in sorted(grass.glob("*.cgid"))}
    release = MO2 / "profiles" / RELEASE
    receipt = {"instance": str(MO2), "started": datetime.now().isoformat(),
               "release": profile_hashes(release), "grass": grass_hashes, "inventory": report}
    save(STATE / "run.json", receipt)
    for folder in deletion_targets():
        if folder == MO2 / "mods" / OUTPUT_MOD:
            for child in folder.iterdir():
                if child.name == "meta.ini":
                    continue
                shutil.rmtree(child) if child.is_dir() else child.unlink()
        elif folder.exists():
            shutil.rmtree(folder)
    for name in ("xLODGen", "TexGen", "DynDOLOD"):
        (OUTPUTS / name).mkdir(parents=True, exist_ok=True)
    print(json.dumps(report, indent=2))


def run_receipt() -> dict:
    value = json.loads((STATE / "run.json").read_text(encoding="utf-8"))
    if value["instance"] != str(MO2):
        raise ValueError("Run receipt belongs to another instance")
    if value["release"] != profile_hashes(MO2 / "profiles" / RELEASE):
        raise ValueError("Release inputs changed during generation; review and restart the chain")
    return value


def stage(phase: str, sources: dict[str, Path] | None = None) -> None:
    closed()
    require_clean_inputs()
    run_receipt()
    previous = {"texgen": "terrain", "dyndolod": "texgen"}.get(phase)
    if previous and not (STATE / f"{previous}-verified.json").is_file():
        raise ValueError(f"Verify {previous} before staging {phase}")
    if phase == "dyndolod" and not (STATE / "grass-verified.json").is_file():
        raise ValueError("Complete the approved three-world grass refresh before DynDOLOD")
    resources = SPEC["resources"]
    sources = sources or {}
    if set(sources) - {resource["mod"] for resource in resources}:
        raise ValueError("Unknown generation resource override")
    if phase == "terrain":
        plugin = MO2 / "mods" / TERRAIN_MOD / TERRAIN_PLUGIN
        if digest(plugin) != SPEC["terrain_plugin_sha256"]:
            raise ValueError("Terrain resource differs from the reviewed 1.5.3 input")
        for resource in resources:
            source = sources.get(resource["mod"], ROOT / resource["source"])
            target = MO2 / "mods" / resource["mod"]
            for rel, expected in resource["files"].items():
                if digest(source / rel) != expected:
                    raise ValueError(f"Generation resource mismatch: {source / rel}")
                if target.exists() and digest(target / rel) != expected:
                    raise ValueError(f"Existing temporary resource differs: {target / rel}")
            if not target.exists():
                shutil.copytree(source, target)
    profile = MO2 / "profiles" / PROFILE
    profile.mkdir(parents=True, exist_ok=True)
    for file in (MO2 / "profiles" / RELEASE).iterdir():
        if file.is_file() and file.suffix.lower() == ".ini":
            shutil.copy2(file, profile / file.name)
    terrain = phase == "terrain"
    for name in FILES:
        lines = read_lines(MO2 / "profiles" / RELEASE / name)
        if name == "modlist.txt":
            lines = [line for line in lines if line[1:] not in {resource["mod"] for resource in resources}]
            lines = [("+" if terrain else "-") + TERRAIN_MOD if line[1:] == TERRAIN_MOD else
                     ("-" if terrain else "+") + OUTPUT_MOD if line[1:] == OUTPUT_MOD else line
                     for line in lines]
            for resource in resources:
                index = next(i for i, line in enumerate(lines) if line[1:] == resource["after"])
                lines.insert(index, ("+" if terrain else "-") + resource["mod"])
        else:
            lines = [line for line in lines if not generated(line.lstrip("*"))
                     and line.lstrip("*").casefold() != TERRAIN_PLUGIN.casefold()]
            if terrain:
                index = next((i + 1 for i, line in enumerate(lines) if line.lstrip("*") == "Dragonborn.esm"),
                             next((i for i, line in enumerate(lines) if line and not line.startswith("#")), len(lines)))
                lines.insert(index, ("*" if name == "plugins.txt" else "") + TERRAIN_PLUGIN)
        write_lines(profile / name, lines)
    # Reuse the existing executable writer so Qt escaping has one implementation.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from install_tools import update_executables
    (STATE / "tool-backup").mkdir(parents=True, exist_ok=True)
    if terrain:
        from install_tools import apply
        path = MO2 / "tools/xLODGen/SSELODGen.ini"
        text, encoding = apply.read_text(path)
        newline = "\r\n" if "\r\n" in text else "\n"
        text = text.replace("\r\n", "\n")
        backup = STATE / "tool-backup/SSELODGen.ini"
        if not backup.exists():
            shutil.copy2(path, backup)
        for level in (4, 8, 16, 32):
            text = apply.pin_section(text, ("SSE LOD Options", f"TerrainGammaLOD{level}"),
                                     f"{SPEC['terrain_gamma']:.2f}", "ini")
        pending = path.with_suffix(".ini.lod-pending")
        pending.write_text(text.replace("\n", newline), encoding=encoding, newline="")
        pending.replace(path)
    update_executables([{"title": "LOD input audit", "binary": sys.executable,
                         "arguments": f'"{Path(__file__).resolve()}" --state "{STATE}" probe {phase}',
                         "working_directory": str(ROOT)}], STATE / "tool-backup", False)
    save(STATE / f"{phase}-prepared.json", {"profile": generation_inputs(profile),
         "raw_profile": profile_hashes(profile), "prepared": datetime.now().isoformat(),
         "terrain_resources": resource_winners(profile) if terrain else {}})
    print(f"Prepared {PROFILE} for {phase}. Run LOD input audit through MO2 before the generator.")


def probe(phase: str) -> None:
    run_receipt()
    hazards = require_clean_inputs()
    if selected_profile(MO2) != PROFILE:
        raise ValueError("Run this probe through MO2 with Dev - LOD Generation selected")
    profile = MO2 / "profiles" / PROFILE
    prepared = json.loads((STATE / f"{phase}-prepared.json").read_text())
    if prepared["profile"] != generation_inputs(profile):
        raise ValueError("Active generation inputs changed after preparation")
    mods = {line[1:] for line in read_lines(profile / "modlist.txt") if line.startswith("+")}
    plugins = [line[1:] for line in read_lines(profile / "plugins.txt") if line.startswith("*")]
    for name in ("Cathedral Landscapes", "Cathedral - 3D Pine Grass", "DynDOLOD Resources SE 3", "Elder Souls - Grass Cache"):
        if name not in mods:
            raise ValueError(f"Required resource mod inactive: {name}")
    if any(generated(p) for p in plugins):
        raise ValueError("Old generated plugins remain active")
    terrain = phase == "terrain"
    resource_mods = {resource["mod"] for resource in SPEC["resources"]}
    if any((name in mods) != terrain for name in resource_mods) or (TERRAIN_PLUGIN in plugins) != terrain:
        raise ValueError("Generation-only inputs do not match the phase")
    actual = {}
    if terrain:
        for resource in SPEC["resources"]:
            for rel, expected in resource["files"].items():
                if digest(MO2 / "mods" / resource["mod"] / rel) != expected:
                    raise ValueError(f"Generation resource changed: {resource['mod']}/{rel}")
        for rel, expected in prepared["terrain_resources"].items():
            actual[rel] = digest(GAME / "Data" / rel)
            if actual[rel] != expected["sha256"]:
                raise ValueError(f"MO2 VFS terrain texture differs from intended winner {expected['mod']}: {rel}")
    else:
        for resource in SPEC["resources"]:
            for rel, expected in resource["files"].items():
                path = GAME / "Data" / rel
                try:
                    actual_hash = digest(path)
                except FileNotFoundError:
                    continue
                if actual_hash == expected:
                    raise ValueError(f"Terrain-only texture remains visible: {resource['mod']}/{rel}")
    terrain_hash = digest(GAME / "Data" / TERRAIN_PLUGIN) if terrain else None
    if terrain and terrain_hash != SPEC["terrain_plugin_sha256"]:
        raise ValueError("MO2 VFS does not expose the correct terrain plugin")
    for plugin in plugins:
        if virtual_header(GAME / "Data" / plugin) != b"TES4":
            raise ValueError(f"Active plugin has no readable TES4 header in the MO2 VFS: {plugin}")
    if not terrain and virtual_header(GAME / "Data" / TERRAIN_PLUGIN) is not None:
        raise ValueError("Generation-only terrain plugin remains visible in the VFS")
    layers = (("xLODGen", "meshes/terrain/tamriel", "*.btr"),) if phase == "texgen" else (
        ("xLODGen", "meshes/terrain/tamriel", "*.btr"),
        ("TexGen", "textures/terrain/lodgen", "*.dds")) if phase == "dyndolod" else ()
    for layer, folder, pattern in layers:
        source = next((OUTPUTS / layer / folder).rglob(pattern), None)
        if source is None:
            raise ValueError(f"Previous output is missing: {layer}/{folder}")
        relative = source.relative_to(OUTPUTS / layer)
        if digest(GAME / "Data" / relative) != digest(source):
            raise ValueError(f"Previous output differs in the VFS: {relative}")
    save(STATE / f"{phase}-probe.json", {"at": datetime.now().isoformat(), "profile": prepared["profile"],
         "raw_profile": profile_hashes(profile),
         "terrain_plugin_sha256": terrain_hash,
         "plugins": plugins, "terrain_resource_sha256": actual, "hazards": hazards,
         "generation_only": dict.fromkeys(("terrain_plugin", *sorted(resource_mods)), terrain)})
    print(f"Verified {phase} inputs through MO2. Evidence: {STATE / (phase + '-probe.json')}")


def inspect_log(text: str, phase: str, plugins: list[str]) -> dict:
    # Logs append sessions. Only the last session can prove the new run.
    parts = re.split(r"(?m)^.*?starting session ", text)
    if len(parts) < 2:
        raise ValueError("No tool session header")
    session = parts[-1]
    started = datetime.strptime(session[:19], "%Y-%m-%d %H:%M:%S")
    loaded = {name.casefold() for name in re.findall(r"\[([^\]\r\n]+\.(?:esp|esm|esl))\] File loaded", session, re.I)}
    missing = {p.casefold() for p in plugins} - loaded
    if missing:
        raise ValueError(f"Tool did not load required active plugins: {sorted(missing)}")
    if any(generated(p) for p in loaded) or ((TERRAIN_PLUGIN.casefold() in loaded) != (phase == "terrain")):
        raise ValueError("Tool loaded incorrect generation-only or old output plugins")
    marker = {"terrain": "LOD generation done.", "texgen": "TexGen completed successfully",
              "dyndolod": "DynDOLOD plugins generated successfully"}[phase]
    if marker not in session:
        raise ValueError(f"Missing completion marker: {marker}")
    if phase == "terrain":
        gamma = {int(level): float(value) for level, value in
                 re.findall(r"\[LOD(4|8|16|32)\] Build diffuse:.*Gamma: ([0-9.]+)", session)}
        if gamma != dict.fromkeys((4, 8, 16, 32), SPEC["terrain_gamma"]):
            raise ValueError(f"Terrain gamma does not match the reviewed resource setting: {gamma}")
        worlds = re.findall(r"\[([^\]]+)\] Generating Terrain LOD", session)
    elif phase == "dyndolod":
        worlds = re.findall(r"generated object LOD for (\S+) successfully", session)
        if "Occlusion.esp completed successfully" not in session:
            raise ValueError("Occlusion did not complete")
        for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
            if not re.search(r"Saving .*" + re.escape(name), session, re.I):
                raise ValueError(f"Generated plugin was not saved: {name}")
    else:
        worlds = []
    if phase != "texgen" and set(SPEC["worldspaces"]) - set(worlds):
        raise ValueError(f"Worldspaces missing: {sorted(set(SPEC['worldspaces']) - set(worlds))}")
    data_line = re.search(r"Using Skyrim Special Edition Data Path: (.+)", session)
    return {"started": started.isoformat(), "worldspaces": worlds,
            "data_path": data_line[1].strip() if data_line else None,
            "diagnostics": [line for line in session.splitlines() if re.search(r"\b(error|warning):", line, re.I)]}


def verify(phase: str, log: Path) -> None:
    closed()
    run_receipt()
    probe_data = json.loads((STATE / f"{phase}-probe.json").read_text())
    expected_generation_only = dict.fromkeys(("terrain_plugin", *(r["mod"] for r in SPEC["resources"])), phase == "terrain")
    if probe_data["generation_only"] != expected_generation_only:
        raise ValueError("Generation-only input evidence does not match the tool phase")
    if probe_data["profile"] != generation_inputs(MO2 / "profiles" / PROFILE):
        raise ValueError("Generation profile changed after the VFS probe")
    result = inspect_log(log.read_text(encoding="utf-8-sig", errors="replace"), phase, probe_data["plugins"])
    if datetime.fromisoformat(result["started"]) < datetime.fromisoformat(probe_data["at"]).replace(microsecond=0):
        raise ValueError("Tool session predates its VFS probe")
    if not result["data_path"] or Path(result["data_path"]).resolve() != (GAME / "Data").resolve():
        raise ValueError("Tool used a different game's Data directory")
    layer = {"terrain": "xLODGen", "texgen": "TexGen", "dyndolod": "DynDOLOD"}[phase]
    if not any(p.is_file() for p in (OUTPUTS / layer).rglob("*")):
        raise ValueError("Generator output is empty")
    if phase == "dyndolod":
        for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
            if not (OUTPUTS / layer / name).is_file():
                raise ValueError(f"Missing output plugin: {name}")
    shutil.copy2(log, STATE / f"{phase}.log")
    result.update(log_sha256=digest(log), probe=probe_data)
    save(STATE / f"{phase}-verified.json", result)
    print(json.dumps(result, indent=2))
    print("Review every diagnostic and the tool's summary before continuing; success markers do not approve warnings.")


def finish() -> None:
    closed()
    receipt = run_receipt()
    if (not (STATE / "grass-verified.json").is_file()
            or receipt.get("grass_regeneration", {}).get("worlds") != SPEC["grass_worlds"]):
        raise ValueError("The approved three-world grass refresh is missing")
    for phase in PHASES:
        if not (STATE / f"{phase}-verified.json").is_file():
            raise ValueError(f"Missing verified phase: {phase}")
    grass = MO2 / "mods" / "Elder Souls - Grass Cache" / "Grass"
    if {p.name: digest(p) for p in grass.glob("*.cgid")} != receipt["grass"]:
        raise ValueError("Grass cache changed during the chain")
    output = MO2 / "mods" / OUTPUT_MOD
    for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
        if digest(output / name) != digest(OUTPUTS / "DynDOLOD" / name):
            raise ValueError(f"Installed generated plugin differs: {name}")
    for profile_name in (RELEASE, "Dev - Classic"):
        profile = MO2 / "profiles" / profile_name
        if not profile.is_dir():
            continue
        mods = read_lines(profile / "modlist.txt")
        enabled = [MO2 / "mods" / line[1:] for line in reversed(mods) if line.startswith("+")]
        for name in FILES:
            lines = read_lines(profile / name)
            if name == "modlist.txt":
                lines = [("-" + line[1:]) if line[1:] in {TERRAIN_MOD, *(r["mod"] for r in SPEC["resources"])} else
                         "+" + OUTPUT_MOD if line[1:] == OUTPUT_MOD else line for line in lines]
            else:
                lines = [line for line in lines if not generated(line.lstrip("*"))
                         and line.lstrip("*").casefold() != TERRAIN_PLUGIN.casefold()]
                prefix = "*" if name == "plugins.txt" else ""
                # ESM/ESL extensions imply masters; .esp masters require the TES4 flag.
                index = len(lines)
                for i, line in enumerate(lines):
                    plugin = line.lstrip("*")
                    if not plugin or plugin.startswith("#"):
                        continue
                    provider = next((folder / plugin for folder in reversed(enabled) if (folder / plugin).is_file()), GAME / "Data" / plugin)
                    with provider.open("rb") as handle:
                        header = handle.read(12)
                    if len(header) != 12 or header[:4] != b"TES4":
                        raise ValueError(f"Invalid plugin header: {provider}")
                    if provider.suffix.casefold() not in (".esm", ".esl") and not int.from_bytes(header[8:12], "little") & 1:
                        index = i
                        break
                lines.insert(index, prefix + "DynDOLOD.esm")
                lines.extend([prefix + "DynDOLOD.esp", prefix + "Occlusion.esp"])
            write_lines(profile / name, lines)
    save(STATE / "finished.json", {"at": datetime.now().isoformat(), "grass_matches_accepted_pins": True,
                                 "targeted_grass_regeneration": receipt.get("grass_regeneration")})
    print("Enabled generated plugins. Run the tree review gate and install_lod.py dry run before publication.")


def main() -> None:
    global STATE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=STATE)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inventory")
    commands.add_parser("clean", help="DELETE fixed generated output roots; requires coordinator approval")
    prepare = commands.add_parser("stage")
    prepare.add_argument("phase", choices=PHASES)
    prepare.add_argument("--resource", action="append", default=[], metavar="MOD=PATH",
                         help="Override a generation resource's extracted source root")
    audit = commands.add_parser("probe")
    audit.add_argument("phase", choices=PHASES)
    check = commands.add_parser("verify")
    check.add_argument("phase", choices=PHASES)
    check.add_argument("--log", required=True, type=Path)
    commands.add_parser("finish")
    args = parser.parse_args()
    STATE = args.state.resolve()
    if args.command == "inventory":
        print(json.dumps(inventory(), indent=2))
    elif args.command == "clean":
        clean()
    elif args.command == "stage":
        sources = {}
        for entry in args.resource:
            if "=" not in entry:
                parser.error("--resource requires MOD=PATH")
            name, path = entry.split("=", 1)
            sources[name] = Path(path).resolve()
        stage(args.phase, sources)
    elif args.command == "probe":
        run_probe(args.phase, lambda: probe(args.phase))
    elif args.command == "verify":
        verify(args.phase, args.log)
    else:
        finish()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(str(error)) from error
