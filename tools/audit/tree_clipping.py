"""Audit winning exterior trees, Dark Forests geometry and navmesh; stage reviewed patches only.

Run: python tools/audit/tree_clipping.py audit
Approve individual rows in disable-list.json or navcut-list.json, or save the review page export as approvals.json, then use build.
Neither command launches MO2/the game or installs/enables a plugin.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys

import numpy as np

from landscape_records import records
from landscape_seams import ROOT, decode_vhgt
from tree_geometry import Geometry, box_aabb, footprint_hit, mesh_intersection, obb, obb_overlap, rotation, transform
from tree_review_gate import GENERATED

sys.path.insert(0, str(ROOT / "tools/upgrade"))
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from stale_forwards import digest, release, relative
from wjlib import BsaReader
from paths import MO2

DF = {"dark_forests_full.esp", "dark_forests_arnima.esp", "dark_forests_solstheim.esp"}
BASE_TYPES = {"TREE", "STAT", "MSTT", "FLOR", "FURN", "DOOR", "ACTI", "CONT"}
OBJECT_TYPES = {"STAT", "MSTT", "FURN", "DOOR", "ACTI", "CONT"}
SCHEMA = 3
PARKED_Z = -30000


def excluded_reference(ref):
    return bool(ref["flags"] & 0x800) or ref["position"][2] <= PARKED_Z or ref["key"].rsplit(":", 1)[-1].casefold() in GENERATED


def exclusion_counts(refs):
    return {"excluded-disabled": sum(bool(ref["flags"] & 0x800) for ref in refs),
            "excluded-parked": sum(ref["position"][2] <= PARKED_Z for ref in refs),
            "excluded-generated": sum(ref["key"].rsplit(":", 1)[-1].casefold() in GENERATED for ref in refs)}


def source_placements(state, paths):
    targets = {identity.casefold(): identity for identity, ref in state["refs"].items()
               if ref["plugin"].casefold() in GENERATED and identity.rsplit(":", 1)[-1].casefold() not in GENERATED}
    normalized = {name: {identity.casefold(): identity for identity in state[name]}
                  for name in ("bases", "worlds", "cells")}
    sources = {}
    for path in paths:
        if path.name.casefold() in GENERATED:
            continue
        masters = []
        for record, world, cell in records(path, {b"TES4", b"REFR"}):
            if record.type == "TES4":
                masters = [data.rstrip(b"\0").decode("cp1252") for tag, data in record.subs if tag == b"MAST"] + [path.name]
                continue
            identity = targets.get(key(record.fid, masters).casefold())
            if identity is None:
                continue
            ref = refrow(record, masters, path.name, world, cell)
            if ref is None:
                sources.pop(identity, None)
                continue
            ref["key"] = identity
            for field, collection in (("base", "bases"), ("world", "worlds"), ("cell", "cells")):
                value = ref[field]
                if value:
                    ref[field] = normalized[collection].get(value.casefold(), value)
            sources[identity] = ref
    comparisons = {}
    for identity in targets.values():
        winner = state["refs"][identity]
        source = sources.get(identity)
        if source is None:
            raise ValueError(f"No non-DynDOLOD source placement for {identity}")
        changed = any(winner[field] != source[field] for field in ("position", "rotation", "scale", "base"))
        comparisons[identity] = {"placement_source": source["plugin"], "placement_winner": winner["plugin"],
                                 "source_position": source["position"], "generated_position": winner["position"],
                                 "stale_dyndolod": changed}
        state["refs"][identity] = source
    state["source_placements"] = comparisons
    return comparisons


def validate_source_targets(state, approvals):
    for row in approvals:
        identity = row["tree"]
        if identity.rsplit(":", 1)[-1].casefold() in GENERATED:
            raise ValueError("DynDOLOD output is generated and cannot be an override target")
        if state["refs"][identity]["plugin"].casefold() in GENERATED:
            raise ValueError("This approval needs a source-safe patch build before DynDOLOD regeneration; overriding the generated winner is forbidden")


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def key(fid, masters):
    if not fid:
        return None
    if fid >> 24 >= len(masters):
        return f"unresolved-{fid:08X}:{masters[-1].casefold()}"
    return f"{fid & 0xFFFFFF:06X}:{masters[fid >> 24].casefold()}"


def link(record, tag, masters):
    data = record.get(tag)
    return key(struct.unpack_from("<I", data)[0], masters) if data else None


def navmesh(data):
    version, crc, world, packed = struct.unpack_from("<IIII", data)
    if version not in (12, 13):
        raise ValueError(f"Unsupported NAVM version {version}")
    position = 16
    count = struct.unpack_from("<I", data, position)[0]
    position += 4
    vertices = np.frombuffer(data, dtype="<f4", count=count*3, offset=position).reshape(-1, 3).astype(float)
    position += count*12
    count = struct.unpack_from("<I", data, position)[0]
    position += 4
    triangles = np.frombuffer(data, dtype="<u2", count=count*8, offset=position).reshape(-1, 8).copy()
    position += count*16
    edge_count = struct.unpack_from("<I", data, position)[0]
    position += 4
    edges = [struct.unpack_from("<IIh", data, position+i*10) for i in range(edge_count)]
    position += edge_count*10
    door_count = struct.unpack_from("<I", data, position)[0]
    position += 4
    doors = [struct.unpack_from("<hII", data, position+i*10) for i in range(door_count)]
    if len(triangles) and triangles[:, :3].max() >= len(vertices):
        raise ValueError("NAVM vertex index outside vertex array")
    return {"version": version, "world_id": world, "parent": packed, "vertices": vertices.tolist(),
            "triangles": triangles.tolist(), "edges": edges, "doors": doors}


class Assets:
    def __init__(self, instance, profile, paths):
        from script_conflicts import release as asset_release
        mounted = asset_release(instance, profile)
        resolved = [(ROOT / row["path"]).resolve() for row in mounted["plugins"]]
        if resolved != [Path(path).resolve() for path in paths]:
            raise ValueError("Record and asset readers resolved different active plugin providers")
        self.roots = [root for _, root in reversed(mounted["roots"])]
        self.archives = [ROOT / row["path"] for row in mounted["archives"] if row["vfs_visible"]]
        self.members = {}
        for archive in self.archives:
            reader = BsaReader(archive)
            try:
                for member in reader.files:
                    if member.endswith((".nif", ".strings")):
                        self.members[member] = archive
            finally:
                reader.close()

    def asset(self, name):
        name = name.replace("/", "\\").lower()
        for root in self.roots:
            path = root / name
            if path.is_file():
                return relative(path), path.read_bytes()
        archive = self.members.get(name)
        if archive:
            reader = BsaReader(archive)
            try:
                return f"{relative(archive)} :: {name}", reader.read(name)
            finally:
                reader.close()
        return None, None


def string_table(data):
    count, size = struct.unpack_from("<II", data)
    start = 8+count*8
    if start+size != len(data):
        raise ValueError("Invalid STRINGS table size")
    result = {}
    for identity, offset in struct.iter_unpack("<II", data[8:start]):
        if offset >= size or identity in result:
            raise ValueError("Invalid STRINGS table index")
        end = data.find(b"\0", start+offset)
        if end < 0:
            raise ValueError("Unterminated STRINGS value")
        raw = data[start+offset:end]
        try:
            result[identity] = raw.decode("utf-8")
        except UnicodeDecodeError:
            result[identity] = raw.decode("cp1252")
    return result


def resolve_names(state, assets, paths, language="english"):
    missing, sources, tables = [], {}, {}

    def names(path):
        if path.name not in tables:
            asset = f"strings/{path.stem}_{language}.strings"
            provider, data = assets.asset(asset)
            tables[path.name] = string_table(data) if data else {}
            if data:
                sources[asset] = {"provider": provider, "sha256": hashlib.sha256(data).hexdigest()}
            else:
                missing.append(asset)
        return tables[path.name]

    for path in paths:
        masters, localized = [], False
        for record, _, _ in records(path, {x.encode() for x in BASE_TYPES | {"TES4", "LCTN", "CELL", "WRLD"}}):
            if record.type == "TES4":
                masters = [d.rstrip(b"\0").decode("cp1252") for t, d in record.subs if t == b"MAST"]+[path.name]
                localized = bool(record.flags & 0x80)
                continue
            identity = key(record.fid, masters)
            if record.type in BASE_TYPES:
                if identity in state["bases"]:
                    state["bases"][identity]["flags"] = record.flags
            full, label = record.get(b"FULL"), record.text(b"EDID")
            if full and localized:
                if len(full) != 4:
                    raise ValueError(f"Localized FULL is not a string ID in {identity}")
                label = names(path).get(struct.unpack("<I", full)[0]) or label
            elif full:
                label = record.text(b"FULL")
            if record.type in BASE_TYPES:
                if identity in state["bases"]:
                    state["bases"][identity]["name"] = label
                continue
            if record.type == "LCTN":
                state["locations"][identity] = label or identity
            elif record.type == "CELL" and identity in state["cells"]:
                state["cells"][identity]["name"] = label
            elif record.type == "WRLD" and identity in state["worlds"]:
                state["worlds"][identity]["name"] = label
        for marker in state.get("markers", {}).values():
            if marker["plugin"] == path.name and marker["name_id"] is not None:
                marker["name"] = names(path).get(marker["name_id"]) or marker["edid"] or marker["key"]
    grouped = defaultdict(list)
    for marker in state.get("markers", {}).values():
        grouped[marker["world"]].append(marker)
    state["marker_index"] = {world: (np.asarray([r["position"][:2] for r in rows]), rows) for world, rows in grouped.items()}
    return {"language": language, "missing_string_tables": missing, "string_inputs": sources}


def winning_df_status(paths, state):
    canonical = {identity.casefold(): identity for identity in state["df_refs"]}
    normalized = {name: {k.casefold(): k for k in state[name]} for name in ("bases", "worlds", "cells")}
    aliases = defaultdict(list)
    for identity in state["refs"]:
        if identity.casefold() in canonical:
            aliases[identity.casefold()].append(identity)
    winners, markers = {}, {}
    for path in paths:
        masters, localized = [], False
        for record, world, cell in records(path, {b"TES4", b"REFR"}):
            if record.type == "TES4":
                masters = [d.rstrip(b"\0").decode("cp1252") for t, d in record.subs if t == b"MAST"]+[path.name]
                localized = bool(record.flags & 0x80)
                continue
            record_key = key(record.fid, masters)
            if world and record.get(b"XMRK") is not None and not record.flags & (0x20 | 0x800) and record.get(b"DATA"):
                full = record.get(b"FULL")
                world_key = key(world, masters)
                markers[record_key.casefold()] = {"key": record_key, "world": normalized["worlds"].get(world_key.casefold(), world_key),
                    "plugin": path.name, "position": list(struct.unpack_from("<3f", record.get(b"DATA"))),
                    "edid": record.text(b"EDID"), "name": record.text(b"FULL") if full and not localized else record.text(b"EDID"),
                    "name_id": struct.unpack("<I", full)[0] if full and localized else None}
            else:
                markers.pop(record_key.casefold(), None)
            identity = canonical.get(record_key.casefold())
            if identity is None:
                continue
            ref = refrow(record, masters, path.name, world, cell)
            classification = "deleted" if record.flags & 0x20 else "initially disabled" if record.flags & 0x800 else "active" if ref else "no placement data"
            source = state["df_original"].get(identity)
            moved = source is not None and ref is not None and any(source[f] != ref[f] for f in ("position", "rotation", "scale"))
            winners[identity] = {"key": identity, "winner": path.name, "flags": record.flags, "state": classification,
                "winner_has_DF_master": any(m.casefold() in DF for m in masters[:-1]), "placement_changed_since_DF": moved}
            for alias in (identity, *aliases[identity.casefold()]):
                state["refs"].pop(alias, None)
            if classification == "active":
                ref["key"] = identity
                for field, collection in (("base", "bases"), ("world", "worlds"), ("cell", "cells")):
                    value = ref[field]
                    if value:
                        ref[field] = normalized[collection].get(value.casefold(), value)
                state["refs"][identity] = ref
    state["markers"] = markers
    state["df_ref_set"] = set(state["df_refs"])
    counts = dict(Counter(row["state"] for row in winners.values()))
    inactive = [r for r in winners.values() if r["state"] != "active"]
    outside = [r for r in winners.values() if r["winner"].casefold() not in DF and not r["winner_has_DF_master"]]
    return {"counts": counts, "winning_records": len(winners), "preserved_inactive": inactive,
            "inactive_by_provider": dict(Counter(r["winner"] for r in inactive)), "later_overrides_without_DF_master": outside,
            "moved_by_later_winner": [r for r in winners.values() if r["placement_changed_since_DF"] and r["winner"].casefold() not in DF],
            "method": "Resolve every plugin's master table independently; match the union of all DFS-touched keys, including vanilla-origin refs. No cleanup absence is inferred."}


def refrow(record, masters, plugin, world, cell):
    position = record.get(b"DATA")
    if position is None or len(position) != 24:
        return None
    values = struct.unpack("<6f", position)
    scale = record.get(b"XSCL")
    return {"key": key(record.fid, masters), "base": link(record, b"NAME", masters), "plugin": plugin,
            "world": key(world, masters) if world else None, "cell": key(cell, masters) if cell else None,
            "position": list(values[:3]), "rotation": list(values[3:]),
            "scale": struct.unpack("<f", scale)[0] if scale else 1., "flags": record.flags,
            "enable_parent": link(record, b"XESP", masters), "primitive": record.get(b"XPRM").hex() if record.get(b"XPRM") else None,
            "layer": int.from_bytes(record.get(b"XTRI"), "little") if record.get(b"XTRI") else None}


def scan(paths):
    bases, refs, cells, worlds, lands, locations, nav = {}, {}, {}, {}, {}, {}, {}
    df_refs, df_original, navcut_examples = set(), {}, {}
    for path in paths:
        masters = []
        wanted = {x.encode() for x in BASE_TYPES | {"TES4"}}
        if path.name.casefold() in DF:
            wanted.add(b"REFR")
        for record, world, cell in records(path, wanted):
            if record.type == "TES4":
                masters = [d.rstrip(b"\0").decode("cp1252") for t, d in record.subs if t == b"MAST"]+[path.name]
            elif record.type in BASE_TYPES:
                identity = key(record.fid, masters)
                bounds = record.get(b"OBND")
                bases[identity] = {"key": identity, "kind": record.type, "plugin": path.name, "edid": record.text(b"EDID"),
                    "model": record.text(b"MODL"), "bounds": list(struct.unpack("<6h", bounds)) if bounds else None,
                    "deleted": bool(record.flags & 0x20), "flags": record.flags}
            else:
                identity = key(record.fid, masters)
                df_refs.add(identity)
                row = refrow(record, masters, path.name, world, cell)
                if row:
                    df_original[identity] = row
    wanted = {x.encode() for x in {"TES4", "REFR", "CELL", "WRLD", "LAND", "LCTN", "NAVM"}}
    for n, path in enumerate(paths):
        print(f"Scanning {n+1}/{len(paths)} {path.name}", flush=True)
        masters = []
        for record, world, cell in records(path, wanted):
            if record.type == "TES4":
                masters = [d.rstrip(b"\0").decode("cp1252") for t, d in record.subs if t == b"MAST"]+[path.name]
                continue
            identity = key(record.fid, masters)
            deleted = bool(record.flags & 0x20)
            if record.type == "WRLD":
                parent_flags = int.from_bytes(record.get(b"PNAM") or bytes(2), "little")
                worlds[identity] = {"key": identity, "edid": record.text(b"EDID"), "name": record.text(b"FULL"),
                    "parent": link(record, b"WNAM", masters) if parent_flags & 1 else None, "deleted": deleted}
            elif record.type == "LCTN":
                locations[identity] = record.text(b"FULL") or record.text(b"EDID") or identity
            elif record.type == "CELL":
                grid = record.get(b"XCLC")
                if world and grid:
                    cells[identity] = {"key": identity, "world": key(world, masters), "grid": list(struct.unpack_from("<ii", grid)),
                        "location": link(record, b"XLCN", masters), "name": record.text(b"FULL") or record.text(b"EDID"), "deleted": deleted}
                elif identity in cells and deleted:
                    cells[identity]["deleted"] = True
            elif record.type == "LAND" and cell:
                owner = key(cell, masters)
                height = record.get(b"VHGT")
                previous = lands.get(owner)
                values = list(decode_vhgt(struct.unpack_from("<f", height)[0], height[4:1093])) if height and not deleted else None
                changed = previous is None or previous["heights"] != values
                lands[owner] = {"key": identity, "plugin": path.name, "height_author": path.name if changed else previous["height_author"],
                    "heights": values, "initial": previous["initial"] if previous else values,
                    "initial_plugin": previous["initial_plugin"] if previous else path.name}
            elif record.type == "REFR":
                row = refrow(record, masters, path.name, world, cell)
                if row is None:
                    refs.pop(identity, None)
                    navcut_examples.pop(identity, None)
                    continue
                base = bases.get(row["base"], {})
                keep = identity in refs or identity in df_refs or base.get("kind") == "TREE" or (world and base.get("kind") in OBJECT_TYPES)
                if keep:
                    refs[identity] = row
                if row["primitive"] and row["layer"] == 49:
                    navcut_examples[identity] = row
                else:
                    navcut_examples.pop(identity, None)
            elif record.type == "NAVM":
                if deleted:
                    nav.pop(identity, None)
                    continue
                data = record.get(b"NVNM")
                if not data:
                    continue
                mesh = navmesh(data)
                mesh_world = key(mesh["world_id"], masters)
                if mesh_world:
                    y, x = struct.unpack("<hh", struct.pack("<I", mesh["parent"]))
                    nav[identity] = {**mesh, "key": identity, "plugin": path.name, "world": mesh_world, "grid": [x, y]}
                else:
                    nav.pop(identity, None)
    return {"bases": bases, "refs": refs, "cells": cells, "worlds": worlds, "lands": lands, "locations": locations,
            "nav": nav, "df_refs": sorted(df_refs), "df_original": df_original, "primitive_examples": list(navcut_examples.values())}


def coordinates(state):
    return {(c["world"], *c["grid"]): c for c in state["cells"].values() if not c["deleted"]}


def terrain_at(state, coords, world, position, initial=False):
    x, y = position[:2]
    cx, cy = math.floor(x/4096), math.floor(y/4096)
    visited = set()
    while world and world not in visited:
        visited.add(world)
        parent = state["worlds"].get(world, {}).get("parent")
        if parent:
            world = parent
            continue
        cell = coords.get((world, cx, cy))
        land = state["lands"].get(cell["key"]) if cell else None
        heights = land.get("initial" if initial else "heights") if land else None
        if heights is None:
            return None
        gx, gy = (x-cx*4096)/128, (y-cy*4096)/128
        ix, iy = min(31, math.floor(gx)), min(31, math.floor(gy))
        fx, fy = gx-ix, gy-iy
        a, b = heights[iy*33+ix:iy*33+ix+2]
        c, d = heights[(iy+1)*33+ix:(iy+1)*33+ix+2]
        height = (a*(1-fx)+b*fx)*(1-fy)+(c*(1-fx)+d*fx)*fy
        return height, land, cell
    return None


def root_profiles(state, coords):
    samples = defaultdict(list)
    for ref in state["refs"].values():
        if ref["flags"] & 0x20 or excluded_reference(ref) or ref["scale"] <= 0:
            continue
        original = state["df_original"].get(ref["key"], ref)
        terrain = terrain_at(state, coords, original["world"], original["position"], True)
        if terrain:
            offset = (terrain[0]-original["position"][2])/original["scale"]
            if abs(offset) <= 1024:
                samples[ref["base"]].append(offset)
    profiles = {}
    for base, offsets in samples.items():
        median = float(np.median(offsets))
        mad = float(np.median(np.abs(np.asarray(offsets)-median)))
        profiles[base] = {"root_offset": median, "mad": mad, "samples": len(offsets),
                          "method": "median normalized reference-to-first-LAND offset; Dark Forests source placement where present"}
    return profiles


def context(state, coords, ref):
    x, y = (math.floor(v/4096) for v in ref["position"][:2])
    cell = coords.get((ref["world"], x, y), {})
    location = state["locations"].get(cell.get("location")) or cell.get("name")
    nearest = None
    if not location and ref["world"] in state.get("marker_index", {}):
        points, markers = state["marker_index"][ref["world"]]
        distances = np.sum((points-np.asarray(ref["position"][:2]))**2, axis=1)
        marker = markers[int(distances.argmin())]
        location = "Near "+(marker.get("name") or marker.get("edid") or marker["key"])
        nearest = {"key": marker["key"], "name": marker.get("name"), "distance_units": round(float(np.sqrt(distances.min())), 1)}
    return {"cell": [x, y], "cell_key": cell.get("key", ref.get("cell")), "worldspace": ref["world"],
            "worldspace_name": state["worlds"].get(ref["world"], {}).get("edid"),
            "location": location or "Unnamed exterior", "nearest_marker": nearest,
            "tree": ref["key"], "tree_provider": ref["plugin"], "tree_position": ref["position"],
            "base": ref["base"], "model": state["bases"].get(ref["base"], {}).get("model"),
            "object_kind": state["bases"].get(ref["base"], {}).get("kind"),
            "object_edid_name": state["bases"].get(ref["base"], {}).get("edid"),
            "object_name": state["bases"].get(ref["base"], {}).get("name"),
            "placement_source": state.get("df_original", {}).get(ref["key"], ref)["plugin"],
            "placement_winner": ref["plugin"],
            "dark_forests": ref["key"] in state.get("df_ref_set", state["df_refs"]),
            **state.get("source_placements", {}).get(ref["key"], {})}


def terrain_findings(state, coords, profiles, tolerance):
    rows, coverage = [], Counter()
    for ref in state["refs"].values():
        base = state["bases"].get(ref["base"], {})
        if base.get("kind") != "TREE" and not (ref["key"] in state.get("df_ref_set", state["df_refs"]) and base.get("kind") in {"STAT", "FLOR"}):
            continue
        if excluded_reference(ref):
            coverage.update(exclusion_counts([ref]))
            continue
        if ref["flags"] & 0x20 or not ref["world"]:
            coverage["disabled_deleted_or_interior"] += 1
            continue
        coverage["eligible"] += 1
        terrain = terrain_at(state, coords, ref["world"], ref["position"])
        profile = profiles.get(ref["base"])
        if not terrain or not profile:
            coverage["missing_land_or_root_profile"] += 1
            continue
        if not math.isfinite(ref["scale"]) or ref["scale"] <= 0:
            coverage["invalid_scale"] += 1
            continue
        height, land, _ = terrain
        delta = ref["position"][2]+profile["root_offset"]*ref["scale"]-height
        limit = max(tolerance, 3*1.4826*profile["mad"]*ref["scale"])
        coverage["compared"] += 1
        if abs(delta) <= limit:
            continue
        before = terrain_at(state, coords, ref["world"], ref["position"], True)
        moved = height-before[0] if before else None
        strong = profile["samples"] >= 8 and profile["mad"] <= 32
        confidence = "high" if strong and moved is not None and abs(moved) > tolerance else "medium" if profile["samples"] >= 4 else "low"
        rows.append({**context(state, coords, ref), "kind": "floating" if delta > 0 else "buried", "delta_units": round(delta, 3),
            "terrain_height": height, "terrain_change_units": moved, "land_winner": land["plugin"], "land_height_last_changed_by": land["height_author"],
            "root_profile": profile, "tolerance_units": limit, "confidence": confidence,
            "cause": f"Terrain last changed by {land['height_author']} under {ref['plugin']}",
            "score": round(abs(delta)*(2 if confidence == "high" else 1), 2), "disable_candidate": ref["key"] in state.get("df_ref_set", state["df_refs"])})
    return rows, dict(coverage)


def clipping_findings(state, coords, geometry, references=None):
    bins = defaultdict(list)
    sector = 512
    boxes = {}
    coverage = Counter()
    owned = set(state["df_refs"])
    for ref in state["refs"].values():
        base = state["bases"].get(ref["base"], {})
        if base.get("kind") not in OBJECT_TYPES or ref["key"] in owned or ref["flags"] & 0x20 or excluded_reference(ref) or not ref["world"]:
            continue
        if base["kind"] == "STAT" and base.get("flags", 0) & 0x800000:
            coverage["editor_marker_references"] += 1
            continue
        bounds = base.get("bounds")
        if not bounds or not base.get("model") or ref["scale"] <= 0:
            continue
        box = obb(ref, bounds)
        lo, hi = box_aabb(box)
        boxes[ref["key"]] = box
        for x in range(math.floor(lo[0]/sector), math.floor(hi[0]/sector)+1):
            for y in range(math.floor(lo[1]/sector), math.floor(hi[1]/sector)+1):
                bins[ref["world"], x, y].append(ref)
    rows, trunk_profiles = [], {}
    selected_refs = state["df_refs"] if references is None else references
    for ordinal, identity in enumerate(selected_refs):
        if ordinal % 500 == 0:
            print(f"Clipping {ordinal}/{len(selected_refs)}, {len(rows)} geometry findings", flush=True)
        ref = state["refs"].get(identity)
        base = state["bases"].get(ref["base"], {}) if ref else {}
        if not ref or ref["flags"] & 0x20 or excluded_reference(ref) or not ref["world"] or base.get("kind") not in {"TREE", "STAT", "FLOR"} or not base.get("model"):
            continue
        model_path = base["model"].replace("\\", "/").casefold()
        if base["kind"] != "TREE" and (model_path.startswith("effects/") or "/effects/" in model_path):
            coverage["non_tree_effect_references"] += 1
            continue
        coverage["eligible_dark_forests"] += 1
        trunk = geometry.trunk(base["model"])
        if trunk is None:
            coverage["missing_trunk_geometry"] += 1
            continue
        trunk_profiles[identity] = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in trunk.items() if k != "triangles"}
        mesh = geometry.load(base["model"])
        bounds = base.get("bounds") or mesh["bounds"]
        box = obb(ref, bounds)
        lo, hi = box_aabb(box)
        neighbors = {}
        for x in range(math.floor(lo[0]/sector), math.floor(hi[0]/sector)+1):
            for y in range(math.floor(lo[1]/sector), math.floor(hi[1]/sector)+1):
                neighbors.update((r["key"], r) for r in bins.get((ref["world"], x, y), []))
        stem = transform(trunk["triangles"], ref)
        for other in neighbors.values():
            other_lo, other_hi = box_aabb(boxes[other["key"]])
            if np.any(lo > other_hi) or np.any(hi < other_lo):
                continue
            if not obb_overlap(box, boxes[other["key"]]):
                continue
            coverage["obb_pairs"] += 1
            target_base = state["bases"][other["base"]]
            target = geometry.load(target_base["model"])
            if target is None:
                coverage["missing_target_geometry_pairs"] += 1
                continue
            building = transform(target["opaque"], other)
            if not len(building):
                coverage["no_opaque_target_pairs"] += 1
                continue
            coverage["narrow_phase_pairs"] += 1
            evidence = mesh_intersection(stem, building)
            kind = "trunk clipping"
            if evidence is None:
                canopy = transform(mesh["canopy"], ref)
                evidence = mesh_intersection(canopy, building) if len(canopy) else None
                kind = "canopy contact"
            if evidence:
                if kind == "trunk clipping" and trunk.get("alpha_tested"):
                    evidence = {**evidence, "confidence": "low", "method": evidence["method"]+"; alpha-tested stem coverage needs visual review"}
                elif kind == "trunk clipping" and trunk.get("stem_inferred"):
                    evidence = {**evidence, "confidence": "medium", "method": evidence["method"]+"; central-stem material classification inferred"}
                rows.append({**context(state, coords, ref), "kind": kind, "object": other["key"], "object_provider": other["plugin"],
                    "object_base": other["base"], "object_model": target_base["model"], "object_position": other["position"],
                    "object_type": target_base["kind"], "object_edid": target_base.get("edid"),
                    "tree_mesh_provider": geometry.sources.get("meshes\\"+base["model"].lower().replace("/", "\\")),
                    "object_mesh_provider": geometry.sources.get("meshes\\"+target_base["model"].lower().replace("/", "\\")),
                    "trunk": trunk_profiles[identity], **evidence, "score": (1000 if kind == "trunk clipping" else 10)+min(500, evidence["crossing_triangle_pairs"]),
                    "disable_candidate": kind == "trunk clipping"})
        coverage["processed_dark_forests"] += 1
    return rows, trunk_profiles, dict(coverage)


def external_formlist_readers(paths, references, instance, profile):
    from script_conflicts import papyrus, release as asset_release
    lists = {}
    for path in paths:
        masters = []
        for record, _, _ in records(path, {b"TES4", b"FLST"}):
            if record.type == "TES4":
                masters = [data.rstrip(b"\0").decode("cp1252") for tag, data in record.subs if tag == b"MAST"]+[path.name]
                continue
            identity = key(record.fid, masters)
            lists[identity] = {"edid": record.text(b"EDID"), "members": [] if record.flags & 0x20 else
                               [key(struct.unpack("<I", data)[0], masters) for tag, data in record.subs if tag == b"LNAM"]}
    relevant = {identity.casefold() for identity in references}
    while True:
        found = {identity.casefold() for identity, row in lists.items()
                 if any(member.casefold() in relevant for member in row["members"] if member)}
        if found <= relevant:
            break
        relevant |= found
    candidates = {identity: row for identity, row in lists.items() if identity.casefold() in relevant}
    needles = {}
    for identity, row in candidates.items():
        local_id = int(identity.split(":")[0], 16)
        tokens = [re.escape(value.encode()) for value in ((row["edid"] or "").casefold(), str(local_id)) if value]
        tokens.append(f"(?:0x)?0*{local_id:x}".encode())
        needles[identity] = (re.compile(rb"(?<![a-z0-9_])(?:" + b"|".join(tokens) + rb")(?![a-z0-9_])"),
                             struct.pack(">I", local_id))
    layout = asset_release(instance, profile)
    files = {}

    def selected(name):
        return name.casefold().endswith((".pex", "_distr.ini", "_swap.ini", "_kid.ini", ".json", ".toml"))

    for archive in layout["archives"]:
        if not archive["vfs_visible"]:
            continue
        reader = BsaReader(ROOT / archive["path"])
        try:
            for name in reader.files:
                if selected(name):
                    files[name.casefold()] = (ROOT / archive["path"], name)
        finally:
            reader.close()
    for _, root in layout["roots"]:
        if root.is_dir():
            for path in root.rglob("*"):
                if path.is_file() and selected(path.name):
                    files[path.relative_to(root).as_posix().replace("/", "\\").casefold()] = (path, None)
    readers, uses, inputs = {}, {}, []
    try:
        for name, (path, member) in files.items():
            if member and path not in readers:
                readers[path] = BsaReader(path)
            data = readers[path].read(member) if member else path.read_bytes()
            inputs.append([name, relative(path), member, hashlib.sha256(data).hexdigest()])
            text = data.lower()
            if name.endswith(".pex"):
                script = papyrus.Reader(data)
                if script.take("I") != 0xFA57C0DE:
                    raise ValueError(f"Not a Skyrim PEX: {name}")
                script.take("BBHQ")
                for _ in range(3):
                    script.wstring()
                text = "\n".join(script.wstring() for _ in range(script.take("H"))).casefold().encode()
            for identity, (pattern, binary) in needles.items():
                if pattern.search(text) or (name.endswith(".pex") and binary in data):
                    uses.setdefault(identity, []).append(name)
    finally:
        for reader in readers.values():
            reader.close()
    return {"readers": uses, "lists": candidates, "inputs": sorted(inputs)}


def disable_safety(state, paths, findings, stamp, out, instance=MO2, profile="1. Elder Souls"):
    references = sorted({row["tree"] for row in findings})
    scanner = ROOT / "tools/audit/TreePlacementPatch/DisableSafety.cs"
    external = external_formlist_readers(paths, references, instance, profile)
    dump(out / "disable-external-readers.json", external)
    signature = {"inputs": stamp, "references": references, "scanner": digest(scanner),
                 "reader": digest(Path(__file__)), "external_inputs": external["inputs"]}
    cache_path = out / "disable-safety.json"
    cached = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    if cached.get("signature") == signature:
        return cached["reasons"]
    request = out / "disable-safety-request.json"
    response = out / "disable-safety-response.json"
    dump(request, {"paths": [str(path.resolve()) for path in paths], "references": references,
                   "externalReaders": external["readers"]})
    subprocess.run(["dotnet", "run", "--project", str(scanner.with_name("TreePlacementPatch.csproj")),
                    "--", "disable-safety", str(request), str(response)], check=True)
    typed = {key.casefold(): value for key, value in json.loads(response.read_text(encoding="utf-8")).items()}
    reasons = {}
    for identity in references:
        blocked = typed.get(identity.casefold(), ["safety scan did not resolve this reference"])
        ref = state["refs"].get(identity)
        if identity not in state["df_refs"]:
            blocked = [*blocked, "not an audited Dark Forests reference"]
        if ref and ref["position"][2] <= PARKED_Z:
            blocked = [*blocked, "reference is parked below the world"]
        reasons[identity] = "; ".join(blocked)
    dump(cache_path, {"signature": signature, "reasons": reasons})
    return reasons


def disable_candidates(rows, safety):
    candidates = {}
    for row in rows:
        row["disable_blocked_reason"] = safety[row["tree"]]
        if not row["disable_blocked_reason"]:
            candidates.setdefault(row["tree"], {"tree": row["tree"], "approved": False, "reasons": []})["reasons"].append(row["id"])
    return list(candidates.values())


def validate_disables(disables, safety):
    for row in disables:
        reason = safety.get(row["tree"], "not an audited reference")
        if reason:
            raise ValueError(f"Cannot disable {row['tree']}: {reason}")


def door_triangle(row):
    return any(int(hit.get("flags", "0"), 0) & 0x0400 or "door or portal" in hit.get("classes", [])
               for hit in row.get("navmesh_hits", []))


def navcut_candidates(rows):
    blocked = {row["tree"] for row in rows if door_triangle(row)}
    candidates = {}
    for row in rows:
        if row.get("dark_forests") and row["tree"] not in blocked:
            candidates.setdefault(row["tree"], {"tree": row["tree"], "approved": False,
                "reason": row["id"], "margin_units": 16, "trunk": row.get("trunk", {})})
    return list(candidates.values())


def validate_navcuts(navcuts, findings):
    blocked = {row["tree"] for row in findings if door_triangle(row)}
    if any(row["tree"] in blocked for row in navcuts):
        raise ValueError("A navcut on a door triangle could stop NPCs from using the door")


def nav_findings(state, coords, trunks, geometry):
    bins = defaultdict(list)
    sector = 256
    coverage = Counter()
    for mesh in state["nav"].values():
        vertices = np.asarray(mesh["vertices"])
        records_ = np.asarray(mesh["triangles"], dtype=int)
        if not len(records_):
            continue
        triangles = vertices[records_[:, :3]]
        doors = {row[0] for row in mesh["doors"]}
        for i, tri in enumerate(triangles):
            if records_[i, 6] & 8:
                continue
            flags = int(records_[i, 6])
            classes = []
            if flags & 0x40:
                classes.append("preferred path")
            if flags & 0x400 or i in doors:
                classes.append("door or portal")
            if flags & 7:
                classes.append("edge link")
            if not classes:
                classes.append("ordinary ground")
            row = (mesh, i, tri, flags, classes)
            for x in range(math.floor(tri[:, 0].min()/sector), math.floor(tri[:, 0].max()/sector)+1):
                for y in range(math.floor(tri[:, 1].min()/sector), math.floor(tri[:, 1].max()/sector)+1):
                    bins[mesh["world"], x, y].append(row)
            coverage["winning_triangles"] += 1
    rows = []
    for identity, profile in trunks.items():
        ref = state["refs"][identity]
        if ref["flags"] & 0x20 or excluded_reference(ref):
            coverage.update(exclusion_counts([ref]))
            continue
        if state["bases"].get(ref["base"], {}).get("kind") not in {"TREE", "STAT"}:
            continue
        center = transform([*profile["center"], 0], ref)
        terrain = terrain_at(state, coords, ref["world"], center)
        if terrain:
            center[2] = terrain[0]
        local_height = (center[2]-ref["position"][2])/ref["scale"]
        if local_height < profile.get("z_bounds", [-1024, 512])[0]-96 or local_height > profile.get("z_bounds", [-1024, 512])[1]+96:
            coverage["trunk_above_or_below_navmesh_height"] += 1
            continue
        radius = profile["radius"]*ref["scale"]
        hits, seen = [], set()
        for x in range(math.floor((center[0]-radius)/sector), math.floor((center[0]+radius)/sector)+1):
            for y in range(math.floor((center[1]-radius)/sector), math.floor((center[1]+radius)/sector)+1):
                for mesh, i, tri, flags, classes in bins.get((ref["world"], x, y), []):
                    if (mesh["key"], i) in seen:
                        continue
                    seen.add((mesh["key"], i))
                    if footprint_hit(center, radius, np.array([tri])):
                        hits.append({"navmesh": mesh["key"], "provider": mesh["plugin"], "triangle": i, "flags": f"0x{flags:04X}", "classes": classes})
        if hits:
            classes = sorted({c for h in hits for c in h["classes"]}, key=lambda c: ["preferred path", "door or portal", "edge link", "ordinary ground"].index(c))
            rows.append({**context(state, coords, ref), "kind": "navmesh obstruction", "navmesh_classes": classes,
                "navmesh_hits": hits, "trunk_radius_units": radius, "footprint_center": center.tolist(), "trunk": profile,
                "confidence": "medium", "score": {"preferred path": 900, "door or portal": 850, "edge link": 800, "ordinary ground": 100}[classes[0]],
                "disable_candidate": False, "cause": "Winning walkable triangle overlaps the trunk footprint; offline detection, not demonstrated pathing failure"})
    return rows, dict(coverage)


def finding_rank(row):
    kind = row["kind"]
    model = (row.get("object_model") or "").replace("\\", "/").casefold()
    architecture = "architecture/" in model or "dungeons/" in model
    if kind == "trunk clipping" and architecture and row["confidence"] != "low":
        priority = 0
    elif kind in ("floating", "buried") and row["confidence"] == "high":
        priority = 1
    elif kind == "navmesh obstruction" and any(c != "ordinary ground" for c in row["navmesh_classes"]):
        priority = 2
    elif kind == "trunk clipping" and row["confidence"] != "low":
        priority = 3
    elif kind == "navmesh obstruction":
        priority = 4
    elif kind in ("floating", "buried"):
        priority = 5
    elif kind == "trunk clipping":
        priority = 6
    else:
        priority = 7
    return not row["dark_forests"], priority, {"high": 0, "medium": 1, "low": 2}[row["confidence"]], -row["score"], row["tree"], row.get("object", "")


def review_cases(rows, limit):
    seen, selected = set(), []
    for row in sorted(rows, key=finding_rank):
        if row["tree"] in seen:
            continue
        seen.add(row["tree"])
        selected.append(row)
        if len(selected) == limit:
            break
    return selected


def screenshots(rows):
    result = []
    for i, row in enumerate(review_cases(rows, 30), 1):
        target = np.asarray(row.get("contact_point") or row.get("footprint_center") or row["tree_position"], dtype=float).copy()
        target[2] = max(target[2], row.get("terrain_height", target[2]))+96
        distance = max(420., abs(row.get("delta_units", 0.)))
        camera = target+np.array([distance, -distance, distance*.524])
        delta = target-camera
        result.append({"id": f"tree-clipping-{i:02}", "case": row["id"], "worldspace": row["worldspace"], "cell": row["cell"],
            "tree": row["tree"], "target": target.tolist(), "camera": {"position": camera.tolist(), "yaw_degrees": math.degrees(math.atan2(delta[0], delta[1])),
                "pitch_degrees": -math.degrees(math.atan2(delta[2], math.hypot(*delta[:2])))},
            "setup": "coc/cow into named world and cell in a dev profile; resolve stable FormKey at runtime; free camera; no disable commands",
            "capture": ["context", "trunk-ground close-up"], "judge": row["kind"], "status": "pending game batch"})
    return {"schema": "elder-souls.tree-audit-camera.v1", "rows": result}


def write_report(out, result):
    rows, counts = result["findings"], result["counts"]
    lines = ["# Dark Forests placement audit", "", "Goal: find misplaced trees and stage only explicitly approved list-owned patches.", "",
             "No MO2/game launch, installation, profile edit or automatic approval occurs.", "", "## Counts", "", "```json", json.dumps(counts, indent=2), "```", "",
             "## Method and limits", "", *["- "+v for v in result["method"]], "", "## Top 10", "",
             "| Rank | Kind | World / cell / location | Tree / provider | Other object or terrain | Measure | Confidence |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for i, row in enumerate(review_cases(rows, 10), 1):
        measure = f"{row['delta_units']:+.1f} units" if "delta_units" in row else str(row.get("crossing_triangle_pairs", len(row.get("navmesh_hits", []))))+" triangle pairs/hits"
        target = row.get("object", row.get("land_height_last_changed_by", ", ".join(row.get("navmesh_classes", []))))
        provider = row.get("object_provider", "")
        lines.append(f"| {i} | {row['kind']} | {row['worldspace_name']} {row['cell']} {row.get('location') or ''} | {row['tree']} / {row['tree_provider']} | {target} {provider} | {measure} | {row['confidence']} |")
    nav_rows = [r for r in rows if r["kind"] == "navmesh obstruction"]
    for classification in ("preferred path", "door or portal", "edge link", "ordinary ground"):
        selected = [r for r in nav_rows if classification in r["navmesh_classes"]]
        lines += ["", f"## Navmesh {classification}", "", f"{len(selected)} unique tree candidates. Classes overlap; do not sum them.", ""]
        lines += [f"- `{r['tree']}` in {r['worldspace_name']} {r['cell']}, {r.get('location') or 'unnamed location'}; {len(r['navmesh_hits'])} triangles; {r['trunk_radius_units']:.1f}-unit radius; {r['tree_provider']}." for r in selected[:10]]
    cleanup = result.get("existing_cleanup")
    if cleanup:
        lines += ["", "## Existing disabled and deleted winners", "",
                  "Every inactive winner is preserved. These flags do not identify the author or establish that manual cleanup is absent.", "",
                  "```json", json.dumps({"counts": cleanup["counts"], "inactive_by_provider": cleanup["inactive_by_provider"],
                    "later_overrides_without_DF_master": len(cleanup["later_overrides_without_DF_master"])}, indent=2), "```",
                  "", "`existing-cleanup.json` resolves each plugin's master table independently, including vanilla-origin references touched by Dark Forests.", ""]
    lines += ["", "## Artifacts", "", "- `report.json` contains every ranked finding, record/asset hashes, root profiles and coverage gaps.",
              "- `disable-list.json` has `approved: false` on every unique candidate. A curator must approve each reference before `build` writes an override.",
              "- `navcut-list.json` contains kept-object options except references on door triangles. `disable-list.json` contains every audited reference that passes the shared source-safety check, independently of the suggested fix.",
              "- `screenshot-rows.json` contains the top 30 camera rows. `navcut-performance-rows.json` specifies the later N=0/50/200 test.",
              "- `review.html` is the offline curator page. Its export is `approvals.json`, which `build` applies when that file is present.",
              "- `staged/` holds uninstalled patch output. Empty approvals produce empty patches, not automatic cleanup.", "", "## Coverage gaps", "", "```json", json.dumps(result["coverage"], indent=2), "```", ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    dump(out / "report.json", result)


def fingerprint(paths, instance, profile):
    result = {"schema": SCHEMA, "plugins": [{"path": relative(p), "plugin": p.name, "sha256": digest(p)} for p in paths]}
    result["profile"] = {name: digest(instance / "profiles" / profile / name) for name in ("modlist.txt", "plugins.txt", "loadorder.txt")}
    return result


def audit(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    paths = release(args.instance, args.profile)
    stamp = fingerprint(paths, args.instance, args.profile)
    cache = out / "record-snapshot.json.gz"
    stamp_path = out / "record-inputs.json"
    if args.reuse and cache.exists() and stamp_path.exists() and json.loads(stamp_path.read_text()) == stamp:
        with gzip.open(cache, "rt", encoding="utf-8") as stream:
            state = json.load(stream)
    else:
        state = scan(paths)
        if fingerprint(paths, args.instance, args.profile) != stamp:
            raise RuntimeError("Load order or plugins changed while reading; rerun on a stable snapshot")
        with gzip.open(cache, "wt", encoding="utf-8", compresslevel=1) as stream:
            json.dump(state, stream, separators=(",", ":"))
        dump(stamp_path, stamp)
    exclusions = exclusion_counts(list(state["refs"].values()))
    cleanup = winning_df_status(paths, state)
    source_comparisons = source_placements(state, paths)
    dump(out / "existing-cleanup.json", cleanup)
    assets = Assets(args.instance, args.profile, paths)
    name_coverage = resolve_names(state, assets, paths)
    coords = coordinates(state)
    profiles = root_profiles(state, coords)
    terrain, terrain_coverage = terrain_findings(state, coords, profiles, args.tolerance)
    geometry = Geometry(assets, out, args.reader_dir)
    clips, trunks, clip_coverage = clipping_findings(state, coords, geometry)
    nav, nav_coverage = nav_findings(state, coords, trunks, geometry)
    rows = sorted(terrain+clips+nav, key=finding_rank)
    for row in rows:
        row["id"] = hashlib.sha256((row["tree"]+"|"+row["kind"]+"|"+row.get("object", "")).encode()).hexdigest()[:16]
    safety = disable_safety(state, paths, rows, stamp, out, args.instance, args.profile)
    candidates = disable_candidates(rows, safety)
    nav_candidates = navcut_candidates(rows)
    counts = {"winning_selected_references": len(state["refs"]), "dark_forests_references": len(state["df_refs"]),
              "findings": len(rows), "by_kind": dict(Counter(r["kind"] for r in rows)), "disable_candidates": len(candidates),
              "navmesh_classes": dict(Counter(c for r in nav for c in r["navmesh_classes"])), "navmesh_unique_trees": len(nav),
              "navcut_candidates": len(nav_candidates),
              "navcut_excluded_door_triangles": len({row["tree"] for row in nav if door_triangle(row)}),
              "by_confidence": dict(Counter(r["confidence"] for r in rows))}
    methods = ["LAND uses the validated signed VHGT decoder and bilinear interpolation within each 33 by 33 cell grid. Parent-world UseLandData is resolved before sampling.",
        f"Root offsets are per-base medians against first LAND, divided by reference scale. The minimum tolerance is {args.tolerance:g} game units, greater than the eight-unit LAND quantization; noisy bases use three robust standard deviations. Sparse profiles lower confidence.",
        "The last LAND override and the last plugin to change its full height grid are separate fields. Texture-only forwards do not become the height-change cause. First LAND is a calibration baseline, not proof of the author's intended planting height.",
        "Broad phase uses 15-axis oriented OBND box separation with full Euler rotation and reference scale. Narrow phase uses PyNifly V30.4.0 SSE/LE render triangles, including NIF parent transforms, from the winning loose asset or plugin-associated BSA.",
        "Named trunk/bark materials are tested across their full height, including roots. Other models use a full-height central-stem inference and receive at most medium confidence; alpha-tested stems receive low confidence. Supported bhk vertices supply ground footprint radii, otherwise the report explicitly names the render fallback. Leaf canopy contact alone is not a disable candidate. Three-ray containment is medium confidence because open render meshes may disagree with physical collision.",
        "NAVM uses version 12/13 vertices, 16-byte triangles, edge links and door triangles, per Mutagen's Skyrim schema. Triangle flags rank preferred paths, doors/portals and edge links before ordinary ground. A trunk footprint within 96 Z units is a candidate, not a demonstrated NPC collision.",
        "All approvals default false. Disable and navcut builders write only under scratch; they preserve winning records and never edit a source plugin or NAVM."]
    original = ROOT / ".scratch/df-lumber/Dark_Forests_FULL.esp"
    original_comparison = None
    if original.exists():
        originals, masters = {}, []
        for record, world, cell in records(original, {b"TES4", b"REFR"}):
            if record.type == "TES4":
                masters = [d.rstrip(b"\0").decode("cp1252") for t, d in record.subs if t == b"MAST"]+[original.name]
            else:
                ref = refrow(record, masters, original.name, world, cell)
                if ref:
                    originals[ref["key"]] = ref
        current = {k: r for k, r in state["df_original"].items() if r["plugin"].lower() == original.name.lower()}
        common = originals.keys() & current.keys()
        original_comparison = {"path": relative(original), "sha256": digest(original), "original_references": len(originals),
            "installed_source_references": len(current), "removed": sorted(originals.keys()-current.keys()),
            "added": sorted(current.keys()-originals.keys()),
            "changed_placement": sum(any(originals[k][f] != current[k][f] for f in ("base", "position", "rotation", "scale")) for k in common),
            "changed_flags": sum(originals[k]["flags"] != current[k]["flags"] for k in common)}
    result = {"schema": SCHEMA, "inputs": stamp, "counts": counts, "method": methods, "geometry_reader": geometry.reader_info,
        "original_dark_forests_comparison": original_comparison,
        "coverage": {**exclusions, "terrain": terrain_coverage, "clipping": clip_coverage, "navmesh": nav_coverage, "geometry_errors": geometry.errors},
        "root_profiles": profiles, "asset_inputs": geometry.sources, "primitive_examples": state["primitive_examples"], "findings": rows}
    result["coverage"]["names"] = name_coverage
    result["coverage"]["source_placements"] = {"compared": len(source_comparisons),
        "stale_dyndolod": sum(row["stale_dyndolod"] for row in source_comparisons.values())}
    result["existing_cleanup"] = cleanup
    write_report(out, result)
    for name, references in (("disable-list.json", candidates), ("navcut-list.json", nav_candidates)):
        path = out / name
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
            if previous.get("inputs") == stamp and previous.get("asset_inputs") == geometry.sources:
                approvals = {r["tree"]: r.get("approved") is True for r in previous["references"]}
                for row in references:
                    row["approved"] = approvals.get(row["tree"], False)
        dump(path, {"schema": SCHEMA, "inputs": stamp, "asset_inputs": geometry.sources, "references": references})
    dump(out / "screenshot-rows.json", screenshots(rows))
    build_plan(args, state, stamp, paths, [], [], out)
    prototype_models(args)
    print(json.dumps({"counts": counts, "report": relative(out / "report.md")}, indent=2), flush=True)


def prototype_models(args):
    from tree_navcut import model_coverage, performance_rows, stage_model
    out = args.out.resolve()
    paths = release(args.instance, args.profile)
    stamp = fingerprint(paths, args.instance, args.profile)
    if json.loads((out / "record-inputs.json").read_text()) != stamp:
        raise ValueError("Record snapshot is stale; rerun audit before staging model prototypes")
    with gzip.open(out / "record-snapshot.json.gz", "rt", encoding="utf-8") as stream:
        state = json.load(stream)
    geometry = Geometry(Assets(args.instance, args.profile, paths), out, args.reader_dir)
    coverage = model_coverage(state, geometry)
    dump(out / "model-navcut-coverage.json", coverage)
    comparison = performance_rows(state, coverage, geometry)
    dump(out / "navcut-comparison-rows.json", comparison)
    dump(out / "navcut-performance-rows.json", {**comparison, "rows": comparison["rows"][:3]})
    staged, errors, used_models = [], [], set()
    for row in coverage:
        if len(staged) >= args.prototype_count:
            break
        if row["model"] in used_models or not row["sha256"]:
            continue
        trunk = geometry.trunk(row["model"])
        if trunk is None:
            errors.append({"base": row["base"], "error": "No supported trunk geometry"})
            continue
        target = out / "staged/model-navcuts/meshes" / row["model"]
        try:
            built = stage_model(geometry, row["model"], target, row["sha256"], trunk)
        except ValueError as error:
            target.unlink(missing_ok=True)
            errors.append({"base": row["base"], "error": str(error)})
            continue
        used_models.add(row["model"])
        staged.append({**built, "base": row["base"]})
    dump(out / "model-navcut-prototype.json", {"staged": staged, "errors": errors, "installed": False,
        "sources": ["https://ck.uesp.net/wiki/NAVCUT", "https://www.nexusmods.com/skyrimspecialedition/mods/116552"],
        "engine_attach_verification": "The documented mechanism is confirmed by live plugin data and the author guide. The 1.6.1170 attach code was not identified; runtime rows remain pending."})
    plan = {"paths": [str(p.resolve()) for p in paths], "output": str((out / "staged/model-navcuts").resolve()),
            "disables": [], "navcuts": [], "references": {}, "navcutTemplate": None, "modelBases": [r["base"] for r in staged]}
    plan_path = out / "model-navcut-plan.json"
    dump(plan_path, plan)
    subprocess.run(["dotnet", "run", "--project", str(ROOT / "tools/audit/TreePlacementPatch/TreePlacementPatch.csproj"), "--", str(plan_path)], check=True)
    report = out / "report.md"
    text = report.read_text(encoding="utf-8").split("\n## Model NAVCUT options")[0]
    text += "\n## Model NAVCUT options\n\nOption A stages separate reviewed-reference boxes. Option B stages hash-pinned meshes and base-flag overrides for the prototypes below.\n\n"
    text += "The source recipe is [Dynamic 3D Model Navcuts](https://www.nexusmods.com/skyrimspecialedition/mods/116552). The [CK NAVCUT page](https://ck.uesp.net/wiki/NAVCUT) describes primitive and NIF cuts.\n\n"
    example = next((r for r in state["primitive_examples"] if r.get("world")), None)
    if example:
        text += f"Winning example `{example['key']}` from `{example['plugin']}` references CollisionMarker `000021:Skyrim.esm`. Its REFR has an XPRM box primitive and XTRI collision layer 49. XPRM stores half-extents; Mutagen exposes full Bounds.\n\n"
    text += "| Base | Model | Provider | Round-trip |\n| --- | --- | --- | --- |\n"
    for row in staged:
        text += f"| {row['base']} | {row['model']} | {row['provider']} | Render geometry unchanged, original collision retained, layer 49 and block order read back |\n"
    text += "\n`model-navcut-coverage.json` lists every Dark Forests TREE base, winning instance counts and mesh hashes/providers. `navcut-comparison-rows.json` specifies baseline, option A and common-base/all-base option B performance rows.\n\n"
    text += "Recommendation: use option A only for reviewed problem references until the game batch establishes option B's cell-attach and frame-time cost. Option B affects every loaded instance of each patched base. Neither option fixes tree/building clipping. No runtime cost or pathing result was measured.\n"
    report.write_text(text, encoding="utf-8")
    if len(staged) < args.prototype_count:
        raise RuntimeError(f"Only {len(staged)} of {args.prototype_count} requested SSE model prototypes succeeded; see model-navcut-prototype.json")
    print(json.dumps({"model_prototypes": len(staged), "bases": [r["base"] for r in staged]}, indent=2))


def build_plan(args, state, stamp, paths, disables, navcuts, out):
    examples = [r for r in state["primitive_examples"] if r.get("layer") == 49 and r.get("world")]
    plan = {"paths": [str(p.resolve()) for p in paths if p.name.casefold() not in GENERATED], "output": str((out / "staged").resolve()), "disables": disables, "navcuts": navcuts,
            "navcutTemplate": examples[0]["key"] if examples else None, "references": {r["tree"]: state["refs"][r["tree"]] for r in disables+navcuts}}
    coords = coordinates(state) if navcuts else {}
    for row in navcuts:
        ref = state["refs"][row["tree"]]
        row["center"] = transform([*row["trunk"]["center"], 0], ref).tolist()
        ground = terrain_at(state, coords, ref["world"], row["center"])
        if ground is None:
            raise ValueError(f"No terrain height for navcut {row['tree']}")
        row["center"][2] = ground[0]
    plan_path = out / "patch-plan.json"
    dump(plan_path, plan)
    project = ROOT / "tools/audit/TreePlacementPatch/TreePlacementPatch.csproj"
    subprocess.run(["dotnet", "run", "--project", str(project), "--", str(plan_path)], check=True)


def apply_approvals(lists, overlay):
    if overlay is None:
        return
    for case, decision in overlay.get("actions", {}).items():
        if decision.get("action") == "move":
            raise ValueError(f"Case {case} records a move intent; the builder cannot apply position fixes yet")
    if overlay.get("schema") != SCHEMA:
        raise ValueError("approvals.json schema does not match the audit")
    for selected, name in zip(lists, ("disable", "navcut")):
        if overlay.get("inputs") != selected["inputs"]:
            raise ValueError("approvals.json input hashes are stale; rerun audit and review again")
        chosen = overlay.get(name, [])
        if not isinstance(chosen, list) or any(not isinstance(item, str) for item in chosen):
            raise ValueError(f"approvals.json {name} must be a list of reference keys")
        known = {row["tree"] for row in selected["references"]}
        if any(item not in known for item in chosen):
            raise ValueError(f"approvals.json names a {name} reference that is not in the list")
        chosen_set = set(chosen)
        for row in selected["references"]:
            row["approved"] = row["tree"] in chosen_set

def build(args):
    from tree_review_gate import OWNED, model_path
    out = args.out.resolve()
    paths = release(args.instance, args.profile)
    assets = Assets(args.instance, args.profile, paths)
    paths = [path for path in paths if path.name.casefold() not in OWNED]
    stamp = fingerprint(paths, args.instance, args.profile)
    overlay_path = out / "approvals.json"
    overlay = json.loads(overlay_path.read_text(encoding="utf-8")) if overlay_path.is_file() else None
    scoped = overlay is not None and "review_scope" in overlay
    if scoped:
        from tree_review_gate import validate
        validate(paths, overlay["review_scope"], overlay.get("disable", []) + overlay.get("navcut", []), assets=assets)
    with gzip.open(out / "record-snapshot.json.gz", "rt", encoding="utf-8") as stream:
        state = json.load(stream)
    lists = [json.loads((out / name).read_text(encoding="utf-8")) for name in ("disable-list.json", "navcut-list.json")]
    for selected in lists:
        if not scoped and selected["inputs"] != stamp:
            raise ValueError("Approval input hashes are stale; rerun audit and review again")
        if len({r["tree"] for r in selected["references"]}) != len(selected["references"]):
            raise ValueError("Duplicate approved reference")
        if any(r["tree"] not in state["df_refs"] for r in selected["references"]):
            raise ValueError("Only audited Dark Forests references can be approved")
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    safety = disable_safety(state, paths, report["findings"], stamp, out, args.instance, args.profile)
    selected_disables = [{"tree": tree} for tree in overlay.get("disable", [])] if overlay else [row for row in lists[0]["references"] if row.get("approved")]
    selected_navcuts = [{"tree": tree} for tree in overlay.get("navcut", [])] if overlay else [row for row in lists[1]["references"] if row.get("approved")]
    validate_disables(selected_disables, safety)
    validate_navcuts(selected_navcuts, report["findings"])
    apply_approvals(lists, overlay)
    source_placements(state, paths)
    reviewed_trees = {r["tree"] for r in selected_disables + selected_navcuts}
    reviewed_models = {model_path(row[field]) for row in report["findings"] if row["tree"] in reviewed_trees
                       for field in ("model", "object_model") if row.get(field)}
    for model, expected in report["asset_inputs"].items():
        if scoped and model not in reviewed_models:
            continue
        provider, data = assets.asset(model)
        if data is None or hashlib.sha256(data).hexdigest() != expected["sha256"] or provider != expected["provider"]:
            raise ValueError(f"Asset changed since review: {model}")
    disables, navcuts = [[r for r in selected["references"] if r.get("approved") is True] for selected in lists]
    validate_source_targets(state, disables + navcuts)
    if {r["tree"] for r in disables} & {r["tree"] for r in navcuts}:
        raise ValueError("A disabled tree cannot also receive a kept-tree navcut")
    geometry = Geometry(assets, out, args.reader_dir) if navcuts else None
    for row in navcuts:
        model = state["bases"][state["refs"][row["tree"]]["base"]]["model"]
        trunk = geometry.trunk(model)
        if trunk is None:
            raise ValueError(f"No current trunk footprint for {row['tree']}")
        row["trunk"] = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in trunk.items() if k != "triangles"}
    build_plan(args, state, stamp, paths, disables, navcuts, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["audit", "build", "prototype-models"], nargs="?", default="audit")
    parser.add_argument("--instance", type=Path, default=MO2)
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/clipping")
    parser.add_argument("--reuse", action="store_true", help="Reuse record snapshot only if every plugin/profile hash matches")
    parser.add_argument("--reader-dir", type=Path, help="PyNifly V30.4.0 io_scene_nifly directory; otherwise download into scratch")
    parser.add_argument("--tolerance", type=float, default=48.)
    parser.add_argument("--prototype-count", type=int, default=2)
    args = parser.parse_args()
    if args.tolerance <= 0 or not math.isfinite(args.tolerance):
        parser.error("--tolerance must be finite and positive")
    if args.out.resolve().is_relative_to(args.instance.resolve()):
        parser.error("--out must be outside the MO2 instance; installation is not supported")
    if args.prototype_count not in (1, 2):
        parser.error("--prototype-count must be 1 or 2")
    {"audit": audit, "build": build, "prototype-models": prototype_models}[args.command](args)


if __name__ == "__main__":
    main()
