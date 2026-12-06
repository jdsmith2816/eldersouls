"""Prepare pinned script patches for the Death compiler without vendoring upstream sources."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

from entry_metadata import load_metadata
ROOT = Path(__file__).resolve().parents[3]
PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from wjlib import BsaReader

SCRIPT_PACKS = {
    "Unofficial Skyrim Special Edition Patch": "core",
    "VIGILANT": "vigilant",
    "Beyond Reach": "arnima",
    "The Wheels of Lull": "wheelsoflull",
    "Obscure's College of Winterhold": "college",
    "GLENMORIL": "glenmoril",
    "Relics of Hyrule": "relicsofhyruledragonborn",
    "Faction - Pit Fighter": "pit-fighter",
}


def script_pack(provider: dict) -> str:
    parts = provider["path"].replace("\\", "/").split("/")
    if "mods" in parts:
        return SCRIPT_PACKS[parts[parts.index("mods") + 1]]
    if "Stock Game" in parts:
        return "core"
    raise ValueError("Unknown script provider: " + provider["path"])


def read_input(source: str) -> bytes:
    if "::" not in source:
        return (ROOT / source).read_bytes()
    path, member = source.split("::", 1)
    reader = BsaReader(ROOT / path)
    try:
        return reader.read(member)
    finally:
        reader.close()


def checked_input(source: str, expected: str) -> bytes:
    data = read_input(source)
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(f"Pinned script input changed: {source}; expected {expected}, found {actual}")
    return data


def apply_patch(source: str, patch: str) -> str:
    original = source.splitlines(keepends=True)
    lines = patch.splitlines(keepends=True)
    if len(lines) < 3 or not lines[0].startswith("--- ") or not lines[1].startswith("+++ "):
        raise ValueError("Expected a unified script patch")
    output = []
    cursor, index = 0, 2
    while index < len(lines):
        match = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n?", lines[index])
        if not match:
            raise ValueError(f"Invalid patch hunk: {lines[index]!r}")
        start = max(0, int(match[1]) - 1)
        if start < cursor or start > len(original):
            raise ValueError("Patch hunks overlap or exceed the source")
        output.extend(original[cursor:start])
        cursor = start
        removed, added = 0, 0
        index += 1
        while index < len(lines) and not lines[index].startswith("@@ "):
            line = lines[index]
            if line[:1] not in (" ", "+", "-"):
                raise ValueError(f"Unsupported patch line: {line!r}")
            if line[0] in " -":
                if cursor >= len(original) or original[cursor] != line[1:]:
                    raise ValueError(f"Patch context differs at source line {cursor + 1}")
                cursor += 1
                removed += 1
            if line[0] in " +":
                output.append(line[1:])
                added += 1
            index += 1
        if removed != int(match[2] or 1) or added != int(match[4] or 1):
            raise ValueError("Patch hunk counts do not match")
    output.extend(original[cursor:])
    return "".join(output)


def build() -> dict:
    output = ROOT / ".scratch/death-entry/source"
    output.mkdir(parents=True, exist_ok=True)
    for source in output.glob("*.psc"):
        source.unlink()
    pins = json.loads((PLUGIN / "scripts/patches/manifest.json").read_text())
    rows = [{"source": "plugins/elder-souls-death/scripts/Source/ESDeathEntry.psc", "output": "Scripts/ESDeathEntry.pex",
             "ship_source": True, "pack": "core"}]
    metadata = load_metadata(PLUGIN)
    for declaration in metadata["declarations"]:
        data = checked_input(declaration["upstream_source"], declaration["upstream_source_sha256"])
        (output / declaration["output"]).write_bytes(data)
    pins["scripts"].extend(metadata["scripts"])
    outputs = [pin["output"].casefold() for pin in pins["scripts"]]
    if len(outputs) != len(set(outputs)):
        raise ValueError("Two pinned script patches write the same PEX")
    for pin in pins["scripts"]:
        if pin.get("upstream_export"):
            from export_entry_source import prepare
            raw = prepare(pin)
        else:
            raw = checked_input(pin["upstream_source"], pin["upstream_source_sha256"])
        provider = pin["winning_pex"]
        provider_path = provider["path"] + ("::" + provider["member"] if provider["member"] else "")
        checked_input(provider_path, pin["winning_pex_sha256"])
        original = raw.decode("utf-8-sig").replace("\r\n", "\n")
        source = output / Path(pin["output"]).with_suffix(".psc").name
        patched = apply_patch(original, (PLUGIN / pin["patch"]).read_text())
        source.write_text(patched, encoding="utf-8", newline="\n")
        rows.append({**pin, "source": source.relative_to(ROOT).as_posix(),
                     "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                     "ship_source": not pin.get("upstream_export", False), "pack": script_pack(provider)})
    manifest = {"schema_version": 1, "declaration_roots": [output.relative_to(ROOT).as_posix(),
                "plugins/elder-souls-death/scripts/Source", "tools/recreate/death/src",
                ".scratch/stock-1170/Data/Source/Scripts"], "scripts": rows}
    (ROOT / ".scratch/death-entry/script-overrides.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(rows)} scripted-entry sources from pinned patches")
    return manifest


if __name__ == "__main__":
    build()
