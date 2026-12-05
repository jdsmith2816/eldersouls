"""Export enabled-profile key evidence, including archived scripts and presets."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
sys.path.insert(0, str(HERE.parent / "death"))
from paths import MO2, GAME
from esp_edit import Plugin
from wjlib import BsaReader
from scan.papyrus import pex

KEY = re.compile(r"key|hotkey|keyboard|scancode", re.I)
SUFFIXES = {".pex", ".psc", ".ini", ".json", ".xml", ".toml", ".cfg", ".txt"}


def audit(profile: str) -> dict:
    base = MO2 / "profiles" / profile
    names = [line[1:] for line in (base / "modlist.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("+")]
    plugins = [line.lstrip("*") for line in (base / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")]
    plugins = list(dict.fromkeys(["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"] + plugins))
    order = {name.lower(): n for n, name in enumerate((base / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines())}
    enabled = {name.lower() for name in plugins}
    winners, archives, plugin_paths = {}, [], {}
    roots = [("overwrite", MO2 / "overwrite")] + [(name, MO2 / "mods" / name) for name in names] + [("Stock Game", GAME / "Data")]
    for mod, root in roots:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in {"meshes", "textures", "music", "sound", "video", "nemesis_engine", "pandora_behaviour_engine"}]
            for filename in files:
                path = Path(folder) / filename
                relative = path.relative_to(root).as_posix().lower()
                if path.suffix.lower() in {".esp", ".esm", ".esl"} and "/" not in relative:
                    plugin_paths.setdefault(relative, path)
                if path.suffix.lower() == ".bsa" and "/" not in relative:
                    stem = re.sub(r" - (textures|meshes|interface|animations|sounds|voices.*)$", "", path.stem, flags=re.I).lower()
                    active = next((stem + suffix for suffix in (".esm", ".esp", ".esl") if stem + suffix in enabled), None)
                    if active:
                        archives.append((order.get(active, -1), mod, path))
                elif path.suffix.lower() in SUFFIXES and filename.lower() != "meta.ini":
                    winners.setdefault(relative, (mod, path, None))
    rows, inputs, counts = [], [], {}
    with ExitStack() as stack:
        for _, mod, path in sorted(archives, key=lambda row: row[0], reverse=True):
            reader = BsaReader(path)
            stack.callback(reader.close)
            for member in reader.files:
                relative = member.replace("\\", "/").lower()
                if Path(relative).suffix in SUFFIXES:
                    winners.setdefault(relative, (mod, path, (reader, member)))
        for relative, (mod, path, archived) in sorted(winners.items()):
            suffix = Path(relative).suffix
            payload = archived[0].read(archived[1]) if archived else path.read_bytes()
            counts[suffix] = counts.get(suffix, 0) + 1
            origin = {"mod": mod, "path": relative, "archive": path.name if archived else None}
            inputs.append({**origin, "sha256": hashlib.sha256(payload).hexdigest()})
            def row(kind, name, value):
                rows.append({**origin, "kind": kind, "name": name, "value": value})
            if suffix == ".pex":
                if not KEY.search(payload.decode("latin1")):
                    continue
                for obj in pex(payload)["objects"]:
                    for variable in obj["variables"]:
                        if KEY.search(variable["name"]) and variable["value"]["kind"] in (3, 4):
                            row("script default", variable["name"], variable["value"]["value"])
                    for state in obj["states"]:
                        for function in state["functions"]:
                            for instruction in function["instructions"]:
                                args = [arg["value"] for arg in instruction["args"]]
                                if any(isinstance(arg, str) and KEY.search(arg) for arg in args):
                                    row("instruction", state["name"] + "." + function["name"], [instruction["op"], args])
            else:
                text = payload.decode("utf-8-sig", errors="replace")
                if suffix == ".json":
                    try:
                        def walk(value, prefix=""):
                            if isinstance(value, dict):
                                for key, child in value.items():
                                    if KEY.search(key) and not isinstance(child, (dict, list)):
                                        row("JSON", prefix + key, child)
                                    walk(child, prefix + key + ".")
                            elif isinstance(value, list):
                                for n, child in enumerate(value):
                                    walk(child, prefix + str(n) + ".")
                        walk(json.loads(text))
                    except ValueError:
                        row("unparsed JSON", "text", text)
                elif suffix == ".xml" and "/fiss/" in relative:
                    try:
                        for element in ET.fromstring(text).iter():
                            if KEY.search(element.tag):
                                row("FISS", element.tag, element.text)
                    except ET.ParseError as error:
                        row("unparsed FISS", "error", str(error))
                else:
                    for n, line in enumerate(text.splitlines(), 1):
                        if KEY.search(line) and not line.lstrip().startswith((";", "#", "//")):
                            row("text", str(n), line)
                        if "controlmap" in relative and not line.lstrip().startswith("//"):
                            row("controlmap", str(n), line)
        for name in plugins:
            path = plugin_paths[name.lower()]
            for record in Plugin(path).records():
                editor_id = record.text(b"EDID") or ""
                if record.type == "GLOB" and KEY.search(editor_id):
                    rows.append({"mod": path.parent.name, "path": name, "kind": "global", "name": editor_id,
                                 "formId": f"{record.fid:08X}", "value": struct.unpack("<f", record.get(b"FLTV"))[0]})
                vmad = record.get(b"VMAD") or b""
                if b"keysgt" in vmad.lower():
                    rows.append({"mod": path.parent.name, "path": name, "kind": "Storm Gate property override", "formId": f"{record.fid:08X}", "value": vmad.hex()})
    return {"profile": profile, "enabledMods": names, "counts": counts, "inputs": inputs, "evidence": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.profile)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"profile": args.profile, "mods": len(result["enabledMods"]), "counts": result["counts"], "evidence": len(result["evidence"])}))
