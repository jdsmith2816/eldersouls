"""Compare the built SPID parser with the 4.4 rules on the original enabled INIs.

Run from the repository root after building the spid-parser-check target:
    python plugins/spell-perk-item-distributor/tests/check_parser.py
The instance is read-only. The reference below does not call the port's parser.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import struct
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
KINDS = ("Spell", "Perk", "Item", "Shout", "LevSpell", "Package", "Outfit", "Keyword", "DeathItem")
SPACE = " \t\n\r\f\v"
U16, U8, U32 = 65535, 255, 4294967295


def number(text: str, base: int = 10) -> int:
    # Windows stoul consumes a numeric prefix and has a 32-bit unsigned long.
    digits = r"[0-9]+" if base == 10 else r"(?:0[xX])?[0-9a-fA-F]+"
    match = re.match(r"\s*([+-]?" + digits + ")", text)
    if match is None:
        raise ValueError(text)
    value = int(match[1], base)
    if abs(value) > U32:
        raise ValueError(text)
    return value & U32


def split_filter(text: str) -> list[str]:
    return text.split(" , ") if text and "NONE" not in text and text.strip(SPACE) else []


def reference(value: str) -> list:
    fields = [part.strip(SPACE) for part in value.split("|")]
    form: list | str = [0, "Skyrim.esm"]
    strings: list[list] = [[], []]
    filters: list[list] = [[], []]
    actor = [U16, U16]
    skill = [U32, U8, U8]
    gender, count, chance = -1, 1, 100.0
    try:
        parts = fields[0].split(" - ")
        form = [number(parts[0], 16), " - ".join(parts[1:])] if len(parts) > 1 else fields[0]
    except (IndexError, ValueError):
        pass
    try:
        for item in split_filter(fields[1]):
            excluded = "NOT" in item
            strings[int(excluded)].append(item.replace("NOT", "", 1).strip(SPACE) if excluded else item.strip(SPACE))
    except IndexError:
        pass
    try:
        for item in split_filter(fields[2]):
            excluded = "NOT" in item
            filters[int(excluded)].append(number(item.replace("NOT", "", 1) if excluded else item, 16))
    except (IndexError, ValueError):
        pass
    try:
        for item in split_filter(fields[3]):
            if "(" in item:
                parts = re.sub(r"[^a-zA-Z0-9]", " ", item).strip(SPACE).split(" ")
                kind = number(parts[0])
                minimum = number(parts[1]) & U8
                maximum = number(parts[2]) & U8 if len(parts) > 2 else U8
                skill = [kind, minimum, maximum]
            else:
                parts = item.split("/")
                minimum = number(parts[0]) & U16
                maximum = number(parts[1]) & U16 if len(parts) > 1 else U16
                actor = [minimum, maximum]
    except (IndexError, ValueError):
        pass
    try:
        item = fields[4]
        if item and "NONE" not in item:
            compact = item.replace(" ", "")
            gender = 0 if compact == "M" else 1 if compact == "F" else number(item)
            if gender >= 1 << 31:
                gender -= 1 << 32
    except (IndexError, ValueError):
        pass
    try:
        item = fields[5]
        if item and "NONE" not in item:
            count = number(item)
            if count >= 1 << 31:
                count -= 1 << 32
    except (IndexError, ValueError):
        pass
    try:
        item = fields[6]
        if item and "NONE" not in item:
            match = re.match(r"\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)", item)
            if match is None:
                raise ValueError(item)
            chance = struct.unpack("<f", struct.pack("<f", float(match[1])))[0]
    except (IndexError, ValueError, OverflowError):
        pass
    assert math.isfinite(chance)
    return [form, strings, filters, actor + skill, gender, count, chance]


def entries(path: Path) -> list[list]:
    # SimpleIni's empty section, case-insensitive keys, multi-key load order.
    values: dict[str, list[str]] = {kind: [] for kind in KINDS}
    names = {kind.casefold(): kind for kind in KINDS}
    section = ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip(SPACE)
        if not line or line.startswith((";", "#")):
            continue
        if line.startswith("[") and "]" in line:
            section = line[1:line.index("]")]
        elif not section and "=" in line:
            key, value = line.split("=", 1)
            kind = names.get(key.strip(SPACE).casefold())
            if kind is not None:
                values[kind].append(value.strip(SPACE))
    return [[kind, *reference(value)] for kind in KINDS for value in values[kind]]


def enabled_files(instance: Path) -> list[Path]:
    profile = instance / "profiles" / "1. Elder Souls" / "modlist.txt"
    winners: dict[str, Path] = {}
    # MO2 stores the highest-priority mod first.
    for line in profile.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("+"):
            for path in sorted((instance / "mods" / line[1:]).glob("*.ini")):
                if path.is_file() and path.suffix == ".ini" and "_DISTR" in path.name:
                    winners.setdefault(path.name.casefold(), path)
    return sorted(winners.values(), key=lambda path: path.name.casefold())


def compare(executable: Path, paths: list[Path]) -> int:
    expected = [entry for path in paths for entry in entries(path)]
    result = subprocess.run([str(executable), *map(str, paths)], check=True, capture_output=True, text=True)
    actual = [json.loads(line) for line in result.stdout.splitlines()]
    if actual != expected:
        for index, (got, want) in enumerate(zip(actual, expected)):
            if got != want:
                raise AssertionError(f"Entry {index}: port={got!r}, reference={want!r}")
        raise AssertionError(f"Entry count differs: port={len(actual)}, reference={len(expected)}")
    return len(actual)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", type=Path, default=ROOT / "MO2")
    parser.add_argument("--executable", type=Path, default=ROOT / "plugins/build/spell-perk-item-distributor/spid-parser-check.exe")
    args = parser.parse_args()
    paths = enabled_files(args.instance)
    assert len(paths) == 12, f"Expected 12 original-profile INIs, found {len(paths)}"
    count = compare(args.executable, paths)
    assert count == 213, f"Expected 213 original-profile entries, found {count}"
    print(f"Original profile: {len(paths)} enabled INIs, {count} identical parsed entries, 0 mismatches")
    fixtures = [
        "Spell = 0x123 - A - B.esp | ActorTypeNPC , NOTActorTypeDragon | 0x12 , NOT0x34 | 15/40 | F | 3 | 12.5",
        "Keyword = TestKeyword",
        "Item = broken - Missing.esp | NONE | 0x12,0x34 | 50 | M | NONE | NONE",
        "Spell = 1 - Test.esp | NONE | NONE | (6 20 80) | 1 | 2 | 100",
        "Spell = 2 - Test.esp | NONE | NONE | (7 10) | 0 | -1 | 0",
        "Spell = 3 - Test.esp | NOTFoo , Bar | 0x12 , XYZ , 0x34 | 15/ | X | X | X",
        "Spell = 4 - Test.esp | NONE | NONE | 65537 | NONE | 4294967295 | 25.25",
        "Spell = 5 - Test.esp | NONE | NONE | 15 , (7 10 90) | NONE | 0 | 75",
    ]
    with tempfile.TemporaryDirectory(prefix="spid-parser-") as folder:
        path = Path(folder) / "fixtures_DISTR.ini"
        path.write_text("\n".join(fixtures), encoding="utf-8")
        print(f"Parser fixtures: {compare(args.executable, [path])} identical parsed entries, 0 mismatches")
    print("Chance epsilon and RNG endpoint assertions: passed")


if __name__ == "__main__":
    main()
