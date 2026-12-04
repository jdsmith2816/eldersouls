"""Install tools.toml in a closed upgrade lane, preserving list-specific settings.

Usage: python tools/upgrade/install_tools.py [--dry-run]
Original tool folders and ModOrganizer.ini are backed up outside the instance.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import tempfile
import tomllib
from configparser import ConfigParser
from pathlib import Path

import apply
from paths import GAME, MO2, ORIGINAL, ROOT, instance_processes

MANIFEST = Path(__file__).with_name("tools.toml")
MARKER = ".elder-souls-tool.json"


def expand(value: str) -> str:
    outputs = (ROOT / "Outputs").as_posix()
    if MO2.is_relative_to(ROOT):
        # Relative to the instance, so Wabbajack remaps it to a folder beside each player's install.
        outputs = MO2.as_posix() + "/.." * len(MO2.relative_to(ROOT).parts) + "/Outputs"
    return value.format(MO2=MO2.as_posix(), GAME=GAME.as_posix(), OUTPUTS=outputs, COMSPEC=os.environ["COMSPEC"])


def ini_values(path: Path) -> dict[tuple[str, str], str]:
    ini = ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    ini.read_string(apply.read_text(path)[0])
    return {(section, key): value for section in ini.sections() for key, value in ini.items(section)}


def migrate(entry: dict, source: Path, baseline: Path | None, stage: Path) -> list[str]:
    changes = []
    for old in sorted(source.rglob("*")):
        if not old.is_file():
            continue
        rel = old.relative_to(source).as_posix()
        if not any(fnmatch.fnmatchcase(rel.casefold(), p.casefold()) for p in entry["preserve"]):
            continue
        original = baseline / rel if baseline else None
        if original and original.is_file() and old.read_bytes() == original.read_bytes():
            continue
        target = stage / rel
        if original and original.is_file() and target.is_file() and old.suffix.lower() == ".ini":
            defaults = ini_values(original)
            text, encoding = apply.read_text(target)
            for path, value in ini_values(old).items():
                if defaults.get(path) != value:
                    text = apply.pin_section(text, path, value, "ini")
                    changes.append(f"{rel}: [{path[0]}] {path[1]}={value}")
            target.write_text(text, encoding=encoding)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, target)
            changes.append(rel)
    if entry["directory"] == "Synthesis":
        path = stage / "PipelineSettings.json"
        pipeline = json.loads(path.read_text(encoding="utf-8-sig"))
        for profile in pipeline["Profiles"]:
            profile["DataPathOverride"] = str(GAME / "Data")
            for patcher in profile["Patchers"]:
                if "RemoteRepoPath" not in patcher:
                    continue
                last = patcher.get("LastSuccessfulRun")
                if not last or not last.get("Commit"):
                    raise ValueError(f"No recorded patcher commit for {patcher['RemoteRepoPath']}")
                patcher.update(PatcherVersioning="Commit", TargetCommit=last["Commit"],
                               AutoUpdateToBranchTip=False, FollowDefaultBranch=False,
                               MutagenVersionType="Manual", ManualMutagenVersion=last["MutagenVersion"],
                               SynthesisVersionType="Manual", ManualSynthesisVersion=last["SynthesisVersion"])
                changes.append(f"Pinned {patcher['RemoteRepoPath']} to {last['Commit']}")
        path.write_text(json.dumps(pipeline, indent=2) + "\n", encoding="utf-8")
    elif entry["directory"] == "BethINI":
        old = ini_values(source / "BethINI.ini")
        profile = old.get(("Directories", "sSkyrim Special EditionGameSettingsPath"),
                          str(MO2 / "profiles" / "1. Elder Souls"))
        (stage / "Bethini.ini").write_text(
            "[General]\nsAppName=Skyrim Special Edition\nbAlwaysSelectGame=0\n"
            "[Directories]\nsSkyrim Special EditionINIPath=" + profile + "\n", encoding="utf-8")
        changes.append("Converted BethINI profile directory to Pie's sSkyrim Special EditionINIPath; game INIs untouched")
    elif entry["directory"] == "zEdit":
        settings = stage / "profiles" / "Skyrim SE" / "settings.json"
        value = json.loads(settings.read_text(encoding="utf-8"))
        value.update(managerPath=str(MO2), modsPath=str(MO2 / "mods"), mergePath=str(MO2 / "mods"))
        settings.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        user = stage / "UserData" / "zEdit"
        user.mkdir(parents=True)
        (user / "profiles.json").write_text(json.dumps([
            {"name": "Skyrim SE", "gameMode": 5, "gamePath": str(GAME), "language": "English"}
        ], indent=2) + "\n", encoding="utf-8")
        (stage / "launch.cmd").write_text(
            '@echo off\nsetlocal\nset "APPDATA=%~dp0UserData"\ncd /d "%~dp0"\n"%~dp0zEdit.exe" %*\n',
            encoding="utf-8", newline="\r\n")
        changes.append("Isolated Electron profile registry through launch.cmd; Skyrim SE points at lane Stock Game")
    return changes


def install(entry: dict, backup_root: Path, dry: bool) -> None:
    target = MO2 / "tools" / entry["directory"]
    key = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
    marker = target / MARKER
    if marker.is_file() and json.loads(marker.read_text())["spec"] == key:
        print(f"current   {entry['name']} {entry['version']}")
        return
    print(f"install   {entry['name']}: {entry['old_version']} -> {entry['version']}")
    if dry:
        return
    source = MO2 / "tools" / entry.get("old_directory", entry["directory"])
    saved = backup_root / entry["directory"] / entry["version"]
    if not saved.exists():
        saved.parent.mkdir(parents=True, exist_ok=True)
        pending = saved.with_name(saved.name + ".pending")
        if pending.exists():
            shutil.rmtree(pending)
        shutil.copytree(source, pending)
        pending.rename(saved)
    with tempfile.TemporaryDirectory(prefix="tool-", dir=backup_root) as directory:
        tmp = Path(directory)
        extracted = tmp / "archive"
        extracted.mkdir()
        src = apply.unpack(entry, extracted, False)
        stage = tmp / "new"
        stage.mkdir()
        for rel, file in apply.select(src, entry.get("files")).items():
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, dest)
        baseline = None
        if "baseline" in entry:
            baseline = tmp / "baseline"
            baseline.mkdir()
            apply.unpack({"nexus": entry["baseline"]}, baseline, False)
            baseline /= entry.get("baseline_root", "")
        changes = migrate(entry, saved, baseline, stage)
        (stage / MARKER).write_text(json.dumps({"spec": key, "version": entry["version"],
                                              "migration": changes}, indent=2) + "\n", encoding="utf-8")
        processes = instance_processes(MO2)
        if processes:
            raise SystemExit(f"The selected instance started during staging: {processes}")
        if target.exists():
            target.rename(tmp / "previous")
        stage.rename(target)
        if source != target and source.exists():
            source.rename(tmp / "legacy")
        for change in changes:
            print(f"migrate   {entry['directory']}: {change}")


def qsettings_decode(value: str) -> str:
    """Decode a QSettings INI QString, not a Python or JSON string."""
    escapes = dict(zip('abfnrtv"\\?\'', '\a\b\f\n\r\t\v"\\?\''))
    result = []
    quoted = False
    was_quoted = False
    chop_limit = 0
    i = 0
    value = value.lstrip(" \t")
    while i < len(value):
        char = value[i]
        i += 1
        if char == '"':
            quoted = not quoted
            was_quoted = True
            if not quoted:
                while i < len(value) and value[i] in " \t":
                    i += 1
                chop_limit = len(result)
        elif char == "\\":
            if i == len(value):
                break
            char = value[i]
            i += 1
            if char in escapes:
                result.append(escapes[char])
            elif char == "x" or char in "01234567":
                digits = "0123456789abcdefABCDEF" if char == "x" else "01234567"
                start = i if char == "x" else i - 1
                while i < len(value) and value[i] in digits:
                    i += 1
                if i > start:
                    result.append(chr(int(value[start:i], 16 if char == "x" else 8) & 0xffff))
            chop_limit = len(result)
        elif char == "," and not quoted:
            raise ValueError("Expected a QSettings QString, not a string list")
        else:
            result.append(char)
    decoded = "".join(result)
    if not was_quoted:
        decoded = decoded[:chop_limit] + decoded[chop_limit:].rstrip(" \t")
    return decoded[1:] if decoded.startswith("@@") else decoded


def qsettings_encode(value: str) -> str:
    """Encode a QString using Qt's INI escapes and optional outer quotes."""
    if value.startswith("@"):
        value = "@" + value
    escapes = dict(zip('\0\a\b\f\n\r\t\v"\\', '0abfnrtv"\\'))
    result = []
    escape_next = False
    for char in value:
        if escape_next and char in "0123456789abcdefABCDEF":
            result.append(f"\\x{ord(char):x}")
            continue
        escape_next = False
        if char in escapes:
            result.append("\\" + escapes[char])
            escape_next = char == "\0"
        elif ord(char) < 32:
            result.append(f"\\x{ord(char):x}")
            escape_next = True
        else:
            result.append(char)
    encoded = "".join(result)
    if any(char in value for char in ";,=") or value.startswith(" ") or value.endswith(" "):
        return '"' + encoded + '"'
    return encoded


def update_executables(entries: list[dict], backup_root: Path, dry: bool) -> None:
    path = MO2 / "ModOrganizer.ini"
    text, encoding = apply.read_text(path)
    text = text.replace("\r\n", "\n")
    original = text
    ini = ConfigParser(interpolation=None, strict=False)
    ini.read_string(text)
    section = ini["customExecutables"]
    titles = {qsettings_decode(value): int(key.split("\\")[0]) for key, value in section.items() if key.endswith("\\title")}
    count = section.getint("size")
    for entry in entries:
        title = entry["title"]
        index = titles.get(title)
        if index is None:
            count += 1
            index = count
            text = apply.pin_section(text, ("customExecutables", f"{index}\\title"), qsettings_encode(title), "ini")
            for field in ["toolbar", "ownicon", "hide"]:
                text = apply.pin_section(text, ("customExecutables", f"{index}\\{field}"), "false", "ini")
            text = apply.pin_section(text, ("customExecutables", f"{index}\\steamAppID"), "", "ini")
        for key, value in entry.items():
            if key == "title":
                continue
            field = "workingDirectory" if key == "working_directory" else key
            rendered = str(value).lower() if isinstance(value, bool) else expand(value)
            ini_key = f"{index}\\{field}"
            if ini_key in section and qsettings_decode(section[ini_key]) == rendered:
                continue
            text = apply.pin_section(text, ("customExecutables", ini_key), qsettings_encode(rendered), "ini")
    text = apply.pin_section(text, ("customExecutables", "size"), str(count), "ini")
    if text == original:
        print("current   MO2 executables")
        return
    print("update    MO2 executables")
    if not dry:
        processes = instance_processes(MO2)
        if processes:
            raise SystemExit(f"Close the selected lane before editing its executables: {processes}")
        backup = backup_root / "ModOrganizer.ini"
        if not backup.exists():
            shutil.copy2(path, backup)
        pending = path.with_suffix(".ini.tooling-pending")
        newline = "\r\n" if b"\r\n" in path.read_bytes() else "\n"
        pending.write_text(text.replace("\r\n", "\n").replace("\n", newline), encoding=encoding, newline="")
        pending.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if MO2 == ORIGINAL:
        raise SystemExit("The 1.5.3 reference lanes/original is read-only; select the Classic instance.")
    processes = instance_processes(MO2)
    if processes:
        raise SystemExit(f"Close MO2 and Skyrim in the selected lane before installing tools: {processes}")
    data = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    backup_root = ROOT / ".scratch" / "tooling-backups" / MO2.relative_to(ROOT)
    if not args.dry_run:
        backup_root.mkdir(parents=True, exist_ok=True)
    for entry in data["tool"]:
        install(entry, backup_root, args.dry_run)
    update_executables(data["executable"], backup_root, args.dry_run)


if __name__ == "__main__":
    main()
