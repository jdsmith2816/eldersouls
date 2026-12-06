"""Pack verified LOD into SSE BSAs without changing any DynDOLOD plugin.

pack reads installed loose output and writes only Outputs/LOD/BSA. verify reads
back every BSA member. install replaces archived loose assets with the verified
BSAs and light-flagged empty loaders. Keep generator layers for reproducibility.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ROOT
from wjlib import BsaReader, write_bsa
from esp_edit import Plugin
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lod_chain as chain

MAX_BYTES = 1_960_000_000
BUDGET = MAX_BYTES - 10_000_000
PREFIX = "Elder Souls - LOD"
STAGE = ROOT / "Outputs" / "LOD" / "BSA"


def partitions(rows: list[dict], budget: int = BUDGET) -> list[list[dict]]:
    chunks, chunk, size = [], [], 0
    for row in rows:
        if row["bytes"] > budget:
            raise ValueError(f"Single LOD file exceeds the BSA budget: {row['path']}")
        if chunk and size + row["bytes"] > budget:
            chunks.append(chunk)
            chunk, size = [], 0
        chunk.append(row)
        size += row["bytes"]
    if chunk:
        chunks.append(chunk)
    return chunks


def source_rows() -> list[dict]:
    source = MO2 / "mods" / chain.OUTPUT_MOD
    return [{"path": p.relative_to(source).as_posix(), "bytes": p.stat().st_size, "sha256": chain.digest(p)}
            for folder in (source / "meshes", source / "textures")
            for p in sorted(folder.rglob("*")) if p.is_file()]


def pack(stage: Path) -> None:
    chain.closed()
    if not (chain.STATE / "finished.json").is_file():
        raise ValueError("Complete the verified loose LOD installation before packing")
    rows = source_rows()
    if not rows:
        raise ValueError("No installed loose LOD meshes or textures to pack")
    plan_path = stage / "plan.json"
    if plan_path.exists() and json.loads(plan_path.read_text())["files"] != rows:
        raise ValueError("BSA stage has different inputs; choose a new --stage")
    stage.mkdir(parents=True, exist_ok=True)
    source = MO2 / "mods" / chain.OUTPUT_MOD
    expected = []
    for texture in (False, True):
        selected = [row for row in rows if row["path"].lower().startswith("textures/") == texture]
        for index, chunk in enumerate(partitions(selected), 1):
            stem = f"{PREFIX}{index:03}"
            name = stem + (" - Textures" if texture else "") + ".bsa"
            target = stage / name
            pending = target.with_suffix(".bsa.partial")
            write_bsa(pending, {"ArchiveFlags": 7, "FileFlags": 2 if texture else 1},
                      [(row["path"], source / row["path"], False) for row in chunk])
            if pending.stat().st_size >= MAX_BYTES:
                raise ValueError(f"BSA exceeds 1.96 GB: {pending}")
            pending.replace(target)
            expected.append({"name": name, "loader": stem + ".esp", "sha256": chain.digest(target),
                             "bytes": target.stat().st_size})
    chain.save(plan_path, {"instance": str(MO2), "files": rows, "archives": expected,
                           "generated_plugins": {name: chain.digest(source / name)
                            for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp")}})
    verify(stage)


def verify(stage: Path) -> dict:
    plan = json.loads((stage / "plan.json").read_text())
    expected = {row["path"].lower().replace("/", "\\"): row for row in plan["files"]}
    found = set()
    for archive in plan["archives"]:
        path = stage / archive["name"]
        if path.stat().st_size >= MAX_BYTES or chain.digest(path) != archive["sha256"]:
            raise ValueError(f"Oversized or changed BSA: {path}")
        reader = BsaReader(path)
        try:
            if reader.version != 105:
                raise ValueError(f"Not an SSE BSA: {path}")
            for name in reader.files:
                if name not in expected or name in found:
                    raise ValueError(f"Unexpected or duplicate archive member: {name}")
                if name.startswith("textures\\") != (" - textures" in path.stem.lower()):
                    raise ValueError(f"Meshes and textures are not separated: {name}")
                if hashlib.sha256(reader.read(name)).hexdigest() != expected[name]["sha256"]:
                    raise ValueError(f"Archived LOD bytes changed: {name}")
                found.add(name)
        finally:
            reader.close()
    if found != set(expected):
        raise ValueError(f"BSA contents are incomplete: {len(set(expected) - found)} missing")
    chain.save(stage / "verified.json", {"files": len(found), "archives": plan["archives"]})
    print(f"Verified {len(found)} unchanged LOD files in {len(plan['archives'])} SSE BSAs")
    return plan


def install(stage: Path) -> None:
    chain.closed()
    plan = verify(stage)
    if plan["instance"] != str(MO2):
        raise ValueError("BSA plan belongs to another instance")
    if source_rows() != plan["files"]:
        raise ValueError("Installed loose output changed after BSA packing")
    source = MO2 / "mods" / chain.OUTPUT_MOD
    for name, expected in plan["generated_plugins"].items():
        if chain.digest(source / name) != expected:
            raise ValueError(f"Generated plugin changed: {name}")
    template = MO2 / "tools" / "CAO" / "profiles" / "SSE" / "DummyPlugin.esp"
    plugin = Plugin(template)
    if plugin.masters != ["Skyrim.esm", "Update.esm"] or list(plugin.records()):
        raise ValueError("CAO archive-loader template is not an empty Skyrim/Update plugin")
    dummy = bytearray(template.read_bytes())
    dummy[8:12] = (int.from_bytes(dummy[8:12], "little") | 0x200).to_bytes(4, "little")
    loaders = sorted({row["loader"] for row in plan["archives"]})
    profile_updates = []
    for profile in (MO2 / "profiles").iterdir():
        if profile.name == chain.PROFILE or not (profile / "modlist.txt").is_file():
            continue
        if "+" + chain.OUTPUT_MOD not in chain.read_lines(profile / "modlist.txt"):
            continue
        if "*DynDOLOD.esp" not in chain.read_lines(profile / "plugins.txt"):
            continue
        for name in ("plugins.txt", "loadorder.txt"):
            lines = [line for line in chain.read_lines(profile / name)
                     if not re.fullmatch(re.escape(PREFIX) + r"[0-9]{3}\.esp", line.lstrip("*"), re.I)]
            prefix = "*" if name == "plugins.txt" else ""
            index = next(i for i, line in enumerate(lines) if line.lstrip("*") == "DynDOLOD.esp")
            lines[index:index] = [prefix + loader for loader in loaders]
            profile_updates.append((profile / name, lines))
    for row in plan["archives"]:
        target = source / row["name"]
        pending = target.with_name(target.name + ".partial")
        shutil.copy2(stage / row["name"], pending)
        if chain.digest(pending) != row["sha256"]:
            raise ValueError(f"Installed BSA copy differs: {target}")
        pending.replace(target)
    for loader in loaders:
        pending = source / (loader + ".partial")
        pending.write_bytes(dummy)
        pending.replace(source / loader)
    for path, lines in profile_updates:
        chain.write_lines(path, lines)
    # The retained generator layers and verified BSAs contain every removed byte.
    for folder in (source / "meshes", source / "textures"):
        shutil.rmtree(folder)
    for name, expected in plan["generated_plugins"].items():
        if chain.digest(source / name) != expected:
            raise ValueError(f"Generated plugin changed during packaging: {name}")
    chain.save(stage / "installed.json", {"archives": plan["archives"], "loaders": loaders,
                "loader_sha256": hashlib.sha256(dummy).hexdigest(),
                "generated_plugins": plan["generated_plugins"],
                "profiles": sorted({path.parent.name for path, _ in profile_updates})})
    print("Installed verified BSAs and light empty loaders; DynDOLOD plugins are unchanged")
    installed(stage)


def installed(stage: Path) -> None:
    receipt = json.loads((stage / "installed.json").read_text())
    source = MO2 / "mods" / chain.OUTPUT_MOD
    for row in receipt["archives"]:
        path = source / row["name"]
        if path.stat().st_size >= MAX_BYTES or chain.digest(path) != row["sha256"]:
            raise ValueError(f"Installed BSA differs: {path}")
    for name, expected in receipt["generated_plugins"].items():
        if chain.digest(source / name) != expected:
            raise ValueError(f"Installed generated plugin changed: {name}")
    for name in receipt["loaders"]:
        path = source / name
        if chain.digest(path) != receipt["loader_sha256"]:
            raise ValueError(f"Installed archive loader changed: {name}")
        loader = Plugin(path)
        if list(loader.records()) or not int.from_bytes(path.read_bytes()[8:12], "little") & 0x200:
            raise ValueError(f"Archive loader must be empty and light-flagged: {name}")
    for name in receipt["profiles"]:
        profile = MO2 / "profiles" / name
        for filename in ("plugins.txt", "loadorder.txt"):
            lines = chain.read_lines(profile / filename)
            prefix = "*" if filename == "plugins.txt" else ""
            if any(prefix + loader not in lines for loader in receipt["loaders"]):
                raise ValueError(f"Archive loader is not active in {name}/{filename}")
            if lines.index(prefix + "Occlusion.esp") != lines.index(prefix + "DynDOLOD.esp") + 1:
                raise ValueError(f"Occlusion must follow DynDOLOD in {name}/{filename}")
    if any((source / folder).exists() for folder in ("meshes", "textures")):
        raise ValueError("Installed packed LOD still has loose meshes or textures")
    print("Verified installed BSA hashes, unchanged generated plugins, and active light loaders")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "verify", "install", "installed"))
    parser.add_argument("--stage", type=Path, default=STAGE)
    args = parser.parse_args()
    {"pack": pack, "verify": verify, "install": install, "installed": installed}[args.action](args.stage.resolve())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(str(error)) from error
