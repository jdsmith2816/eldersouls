"""Measure the retained grass cache's exposure to the installed terrain and tree repairs.

Read-only for the instance. Reports actual decoded height deltas and checks that
all approved tree overrides change only Initially Disabled, not placement or data.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audit"))
from landscape_records import records
from landscape_seams import decode_vhgt
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lod_chain as chain


def read_selected(path: Path, wanted: set[str] | None = None, kind: str = "LAND") -> dict:
    masters, lands, worlds, cells, refs = [], {}, {}, {}, {}
    wanted_types = {b"TES4", b"WRLD", b"CELL", b"LAND"} if kind == "LAND" else {b"TES4", b"REFR"}
    for record, world, cell in records(path, wanted_types):
        if record.type == "TES4":
            masters = [data.rstrip(b"\0").decode("cp1252").casefold() for tag, data in record.subs if tag == b"MAST"] + [path.name.casefold()]
            continue
        def key(fid):
            return f"{fid & 0xFFFFFF:06x}:{masters[fid >> 24]}" if fid else "Null"
        identity = key(record.fid)
        if record.type == "WRLD":
            worlds[identity] = record.text(b"EDID")
        elif record.type == "CELL" and world:
            grid = record.get(b"XCLC")
            if grid:
                cells[identity] = {"world": key(world), "grid": list(struct.unpack_from("<ii", grid))}
        elif wanted is not None and identity not in wanted:
            continue
        elif record.type == "LAND":
            data = record.get(b"VHGT")
            if data:
                lands[identity] = {"cell": key(cell), "world": key(world),
                    "heights": decode_vhgt(struct.unpack_from("<f", data)[0], data[4:1093])}
        elif record.type == "REFR":
            canonical = []
            for tag, data in record.subs:
                if tag == b"NAME":
                    value = key(struct.unpack("<I", data)[0])
                elif tag == b"XESP":
                    value = key(struct.unpack_from("<I", data)[0]) + ":" + data[4:].hex()
                elif tag == b"DATA":
                    value = struct.unpack("<6f", data)
                elif tag == b"XSCL":
                    value = struct.unpack("<f", data)
                else:
                    value = data.hex()
                canonical.append((tag.decode("ascii"), value))
            refs[identity] = {"flags": record.flags, "data": sorted(canonical)}
    return {"lands": lands, "worlds": worlds, "cells": cells, "refs": refs}


def report(previous: Path) -> dict:
    root, mo2 = chain.ROOT, chain.MO2
    receipt = json.loads((root / ".scratch/terrain-install/installation.json").read_text())
    current = mo2 / "mods/Elder Souls - Landscape Fixes/Elder Souls - Landscape Fixes.esp"
    if chain.digest(previous) != receipt["before_mo2_sha256"] or chain.digest(current) != receipt["mo2_sha256"]:
        raise ValueError("Terrain before/after files do not match the installation receipt")
    after = read_selected(current)
    wanted = set(after["lands"])
    plan = json.loads((root / "tools/fix/landscape/plan.json").read_text())
    baseline, worlds, cells = {}, {}, {}
    irrelevant_source_changes = []
    for entry in plan["inputs"]:
        path = root / entry["path"]
        selected = read_selected(path, wanted)
        actual = chain.digest(path)
        if actual != entry["sha256"]:
            if selected["lands"]:
                raise ValueError(f"Pinned source with affected LAND changed: {entry['path']}")
            irrelevant_source_changes.append({"path": entry["path"], "sha256": actual, "affected_land_records": 0})
        baseline.update(selected["lands"])
        worlds.update(selected["worlds"])
        cells.update(selected["cells"])
    preinstall = dict(baseline)
    preinstall.update(read_selected(previous)["lands"])
    worlds.update(after["worlds"])
    cells.update(after["cells"])
    cached = set()
    for path in (mo2 / "mods/Elder Souls - Grass Cache/Grass").glob("*.cgid"):
        match = re.fullmatch(r"(.+)x(-?\d+)y(-?\d+)\.cgid", path.name, re.I)
        if not match:
            raise ValueError(f"Unrecognized grass-cache filename: {path.name}")
        cached.add((match[1].casefold(), int(match[2]), int(match[3])))
    cached_worlds = {world for world, _, _ in cached}
    rows = []
    for key, land in sorted(after["lands"].items()):
        world = worlds[land["world"]]
        grid = cells[land["cell"]]["grid"]
        delta = [abs(a - b) for a, b in zip(land["heights"], preinstall[key]["heights"])]
        cache_delta = [abs(a - b) for a, b in zip(land["heights"], baseline[key]["heights"])]
        rows.append({"land": key, "world": world, "cell": land["cell"], "grid": grid,
            "world_has_grass_cache": world.casefold() in cached_worlds,
            "cell_has_grass_cache": (world.casefold(), *grid) in cached,
            "changed_vertices_since_install": sum(d > 0 for d in delta),
            "max_height_change_since_install": max(delta),
            "max_height_change_vs_unpatched_source": max(cache_delta),
            "interior_changed_vertices": sum(d > 0 and i % 33 not in (0, 32) and i // 33 not in (0, 32) for i, d in enumerate(delta))})
    tree_plan = json.loads((root / ".scratch/tree-build2/current-audit/patch-plan.json").read_text())
    wanted_refs = {row["tree"].casefold() for row in tree_plan["disables"]}
    source_files = {Path(path).name.casefold(): Path(path) for path in tree_plan["paths"]}
    by_plugin = {}
    for key in wanted_refs:
        plugin = tree_plan["references"][next(k for k in tree_plan["references"] if k.casefold() == key)]["plugin"].casefold()
        by_plugin.setdefault(plugin, set()).add(key)
    source_refs = {}
    for plugin, keys in by_plugin.items():
        source_refs.update(read_selected(source_files[plugin], keys, "REFR")["refs"])
    tree_path = mo2 / "mods/Elder Souls - Tree Placement/Elder Souls - Tree Placement.esp"
    installed = read_selected(tree_path, wanted_refs, "REFR")["refs"]
    if set(installed) != wanted_refs or set(source_refs) != wanted_refs:
        raise ValueError("Tree comparison does not cover every approved disable")
    for key in wanted_refs:
        before, final = source_refs[key], installed[key]
        if final["flags"] != before["flags"] | 0x800 or final["data"] != before["data"]:
            raise ValueError(f"Tree patch changes more than Initially Disabled: {key}")
    changed = [row for row in rows if row["world_has_grass_cache"] and row["max_height_change_since_install"] > 0]
    return {"terrain_install_at": receipt["at"], "previous_sha256": chain.digest(previous),
        "installed_sha256": chain.digest(current), "land_records": len(rows),
        "changed_grass_world_land_cells": len(changed),
        "changed_vertices": sum(row["changed_vertices_since_install"] for row in changed),
        "max_height_change": max((row["max_height_change_since_install"] for row in changed), default=0),
        "interior_changed_vertices": sum(row["interior_changed_vertices"] for row in changed),
        "world_counts": dict(Counter(row["world"] for row in changed)), "cells": rows,
        "irrelevant_source_hash_changes": irrelevant_source_changes,
        "tree_disables": {"count": len(wanted_refs), "only_initially_disabled_changed": True,
            "plugin_sha256": chain.digest(tree_path),
            "effect_inference": "Disables remove tree geometry and its raycast exclusions; they add no new grass obstacles. The old cache can retain empty footprints; no existing cached grass is moved by these flags."},
        "limits": "World/cell CGID existence is not proof that a changed vertex has grass. Maximum deltas include boundary vertices only and are not measured grass displacement. The pre-cache exact load-order snapshot is unavailable; the unpatched-source column also exposes the retained Bonemist repair."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, default=chain.ROOT / ".scratch/flat-rows/expanded/installed-bonemist-baseline.esp")
    parser.add_argument("--out", type=Path, default=chain.STATE / "grass-risk.json")
    args = parser.parse_args()
    result = report(args.previous)
    chain.save(args.out, result)
    print(json.dumps({key: value for key, value in result.items() if key not in ("cells", "limits")}, indent=2))
    print(f"Per-cell deltas: {args.out}")


if __name__ == "__main__":
    main()
