"""Read-only LAND border audit. Run with --help for paths and thresholds."""
from __future__ import annotations

import argparse
from array import array
import base64
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import gc
import gzip
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/upgrade"))
from stale_forwards import BASE_MASTERS, digest, release, relative

PROJECT = Path(__file__).with_suffix(".csproj")
DLL = PROJECT.parent / "bin/Debug/net9.0/landscape_seams.dll"
DIRECTIONS = {"W": [(0, y) for y in range(33)], "E": [(32, y) for y in range(33)],
              "S": [(x, 0) for x in range(33)], "N": [(x, 32) for x in range(33)]}
QDIR = {"W": [(0, y) for y in range(17)], "E": [(16, y) for y in range(17)],
        "S": [(x, 0) for x in range(17)], "N": [(x, 16) for x in range(17)]}
DEFAULT = "default:dirt02.dds"


def decode_vhgt(offset, gradients):
    """Return row-major absolute game-unit heights, including the first delta."""
    if len(gradients) != 1089 or not math.isfinite(offset):
        raise ValueError("VHGT requires a finite offset and 33 by 33 signed deltas")
    result = array("d")
    row = offset
    for y in range(33):
        row += int.from_bytes(gradients[y * 33:y * 33 + 1], signed=True)
        height = row
        result.append(height * 8)
        for x in range(1, 33):
            value = gradients[y * 33 + x]
            height += value if value < 128 else value - 256
            result.append(height * 8)
    return result


def texture_grid(layers):
    """Build the four 17 by 17 weight grids from sparse ATXT/VTXT data."""
    bases = {q: DEFAULT for q in range(4)}
    alpha = defaultdict(lambda: defaultdict(float))
    slots = set()
    for layer in layers:
        q = layer["quadrant"]
        if q not in range(4):
            raise ValueError("Invalid LAND quadrant")
        texture = layer["texture"] if layer["texture"] != "Null" else DEFAULT
        if not layer["alpha"]:
            bases[q] = texture
            continue
        slot = (q, layer["number"])
        if slot in slots:
            raise ValueError(f"Duplicate ATXT slot {slot}")
        slots.add(slot)
        positions = set()
        for value in layer["values"] or []:
            position, opacity = value["position"], value["opacity"]
            if position not in range(289) or position in positions:
                raise ValueError("Invalid or duplicate VTXT position")
            if not math.isfinite(opacity) or not 0 <= opacity <= 1:
                raise ValueError("VTXT opacity must be finite and between zero and one")
            positions.add(position)
            alpha[q, position][texture] += opacity
    grids = {}
    for q in range(4):
        default = ((bases[q], 1.0),)
        for position in range(289):
            weights = alpha.get((q, position))
            if not weights:
                grids[q, position] = default
                continue
            weights[bases[q]] += max(0.0, 1.0 - sum(weights.values()))
            total = sum(weights.values())
            grids[q, position] = tuple(sorted((t, round(w / total, 7)) for t, w in weights.items() if w > 0))
    return grids


@dataclass
class Cell:
    record: dict
    land: dict | None = None
    geometry: dict = field(default_factory=dict)
    textures: dict = field(default_factory=dict)
    authors: dict = field(default_factory=dict)
    history: list = field(default_factory=list)


class Snapshot:
    """Each CELL owns metadata; each LAND child wins independently of its CELL."""
    def __init__(self):
        self.worlds, self.cells, self.ltex, self.txst = {}, {}, {}, {}
        self.locations, self.markers, self.keywords = {}, {}, {}
        self.material_authors = {}
        self.rows = Counter()
        self._intern = {}

    def intern(self, value):
        return self._intern.setdefault(value, value)

    def consume(self, row):
        kind = row["kind"]
        self.rows[kind] += 1
        if kind != "cell":
            target = {"world": self.worlds, "ltex": self.ltex, "txst": self.txst,
                      "location": self.locations, "marker": self.markers, "keyword": self.keywords}[kind]
            if kind in ("ltex", "txst"):
                fields = ("txst",) if kind == "ltex" else ("diffuse", "normal")
                previous = target.get(row["key"])
                if previous is None or any(previous.get(name) != row.get(name) for name in fields):
                    self.material_authors[row["key"]] = row["plugin"]
            target[row["key"]] = row
            return
        key = row["key"]
        cell = self.cells.get(key)
        if cell is None:
            cell = self.cells[key] = Cell(row)
        else:
            # An omitted XCLC on a deleted/stub CELL must not discard known coordinates.
            row["x"] = row["x"] if row["x"] is not None else cell.record["x"]
            row["y"] = row["y"] if row["y"] is not None else cell.record["y"]
            cell.record = row
        land = row.pop("land")
        if land is None:
            return
        plugin = row["plugin"]
        cell.history.append({"plugin": plugin, "land": land["key"], "deleted": land["deleted"]})
        old_geometry, old_textures = cell.geometry, cell.textures
        cell.geometry, cell.textures = {}, {}
        if not land["deleted"]:
            heights = decode_vhgt(land["offset"], base64.b64decode(land["gradients"])) if land["gradients"] is not None else None
            triples = {name: base64.b64decode(land[name]) if land[name] else None for name in ("normals", "colors")}
            for name, values in triples.items():
                if values is not None and len(values) != 3267:
                    raise ValueError(f"Invalid {name} size in {land['key']}")
            for direction, points in DIRECTIONS.items():
                cell.geometry["height:" + direction] = tuple(heights[y * 33 + x] for x, y in points) if heights is not None else None
                for name, values in triples.items():
                    cell.geometry[name + ":" + direction] = bytes(v for x, y in points for v in values[(y * 33 + x) * 3:(y * 33 + x) * 3 + 3]) if values is not None else None
            grids = texture_grid(land["layers"])
            for q in range(4):
                for direction, points in QDIR.items():
                    cell.textures[f"{q}:{direction}"] = self.intern(tuple(self.intern(grids[q, y * 17 + x]) for x, y in points))
        for component in old_geometry.keys() | old_textures.keys() | cell.geometry.keys() | cell.textures.keys():
            previous = old_geometry.get(component, old_textures.get(component))
            value = cell.geometry.get(component, cell.textures.get(component))
            if value != previous or component not in cell.authors:
                cell.authors[component] = plugin
        alpha_counts = Counter(layer["quadrant"] for layer in land["layers"] if layer["alpha"])
        cell.land = {"key": land["key"], "deleted": land["deleted"], "plugin": plugin, "flags": land["flags"],
                     "max_alpha_layers": max(alpha_counts.values(), default=0)}

    @classmethod
    def load(cls, file):
        value = cls()
        with gzip.open(file, "rt", encoding="utf-8-sig") as stream:
            for line in stream:
                value.consume(json.loads(line))
        value._intern.clear()
        return value

    def palette(self):
        result, details = {DEFAULT: "landscape/dirt02.dds|landscape/dirt02_n.dds"}, {DEFAULT: {"ltex": "engine default", "txst": "engine default", "diffuse": "landscape/dirt02.dds"}}
        for key, texture in self.ltex.items():
            txst = self.txst.get(texture["txst"], {})
            diffuse, normal = txst.get("diffuse"), txst.get("normal")
            canonical = "|".join((p or "").replace("\\", "/").lower() for p in (diffuse, normal)) if diffuse else key
            result[key] = canonical
            details[key] = {"ltex": texture.get("edid") or key, "ltex_key": key, "ltex_plugin": texture["plugin"],
                            "txst": txst.get("edid") or texture["txst"], "txst_key": texture["txst"],
                            "txst_plugin": txst.get("plugin"), "diffuse": diffuse, "normal": normal,
                            "ltex_texture_last_changed_by": self.material_authors.get(key),
                            "txst_paths_last_changed_by": self.material_authors.get(texture["txst"])}
        return result, details

    def coordinates(self):
        indexed = {}
        for cell in self.cells.values():
            r = cell.record
            if r.get("topCell") or r["deleted"] or r["x"] is None or r["y"] is None or self.worlds[r["world"]]["deleted"]:
                continue
            identity = (r["world"], r["x"], r["y"])
            if identity in indexed and indexed[identity].record["key"] != r["key"]:
                raise ValueError(f"Two winning CELLs at {identity}")
            indexed[identity] = cell
        resolved = {}

        def terrain(world, x, y, visiting):
            identity = (world, x, y)
            if identity in resolved:
                return resolved[identity]
            if world in visiting:
                raise ValueError(f"Cyclic parent-world LAND inheritance at {world}")
            own = indexed.get(identity)
            metadata = self.worlds[world]
            parent = metadata.get("parent")
            if "UseLandData" in (metadata.get("parentFlags") or "") and parent in self.worlds:
                inherited = terrain(parent, x, y, visiting | {world})
                if own and inherited:
                    record = {**own.record, "terrain_world": inherited.record.get("terrain_world", parent),
                              "terrain_cell_key": inherited.record.get("terrain_cell_key", inherited.record["key"])}
                    own = Cell(record, inherited.land, inherited.geometry, inherited.textures, inherited.authors, inherited.history)
            resolved[identity] = own
            return own

        return {identity: terrain(*identity, set()) for identity in indexed}


def canonical_weights(samples, palette):
    result = []
    for sample in samples:
        weights = defaultdict(float)
        for texture, weight in sample:
            weights[palette.get(texture, texture)] += weight
        result.append({texture: round(weight, 7) for texture, weight in weights.items()})
    return result

def compare_textures(a, b, palette, threshold):
    if a == b:
        return None
    left, right = canonical_weights(a, palette), canonical_weights(b, palette)
    differences, dominant = [], []
    for i, (wa, wb) in enumerate(zip(left, right)):
        delta = max((abs(wa.get(t, 0) - wb.get(t, 0)) for t in wa.keys() | wb.keys()), default=0)
        da = max(wa, key=wa.get)
        db = max(wb, key=wb.get)
        if da != db:
            dominant.append(i)
        if delta > threshold:
            differences.append((i, delta))
    if not differences:
        return None
    return {"max_weight_difference": max(d for _, d in differences), "vertices": [i for i, _ in differences],
            "dominant_changed_vertices": dominant,
            "textures_a": sorted({t for sample in a for t, _ in sample}),
            "textures_b": sorted({t for sample in b for t, _ in sample}),
            "worst_sample": max(differences, key=lambda item: item[1])[0]}


def compare_vectors(a, b, normal):
    if a == b:
        return None
    if a is None or b is None:
        return None
    worst, vertices = 0.0, []
    for i in range(33):
        va, vb = a[3 * i:3 * i + 3], b[3 * i:3 * i + 3]
        if normal:
            va = [v if v < 128 else v - 256 for v in va]
            vb = [v if v < 128 else v - 256 for v in vb]
            na, nb = math.sqrt(sum(v * v for v in va)), math.sqrt(sum(v * v for v in vb))
            delta = math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(va, vb)) / (na * nb))))) if na and nb else (180.0 if va != vb else 0.0)
        else:
            delta = max(abs(x - y) for x, y in zip(va, vb))
        if delta > 1e-5:
            vertices.append(i)
            worst = max(worst, delta)
    return (worst, vertices) if vertices else None


def side(cell, component):
    return {"cell": [cell.record["x"], cell.record["y"]], "cell_key": cell.record["key"],
            "cell_edid": cell.record.get("edid"), "location": cell.record.get("location"),
            "land": cell.land["key"] if cell.land else None,
            "winner": cell.land["plugin"] if cell.land else None,
            "boundary_last_changed_by": cell.authors.get(component),
            "terrain_world": cell.record.get("terrain_world", cell.record["world"]),
            "terrain_cell_key": cell.record.get("terrain_cell_key", cell.record["key"]),
            "max_alpha_layers": cell.land.get("max_alpha_layers", 0) if cell.land else 0,
            "land_history": cell.history}


def audit(snapshot, threshold=0.15, height_epsilon=0.001):
    cells = snapshot.coordinates()
    palette, details = snapshot.palette()
    findings = {}

    def emit(kind, a, b, edge, ca, cb, metrics, ax, ay, bx, by):
        world = a.record["world"]
        identity = f"{world}|{a.record['x']},{a.record['y']}|{edge}|{kind}"
        sa, sb = side(a, ca), side(b, cb)
        row = {"id": identity, "kind": kind, "world_key": world,
               "world": snapshot.worlds[world].get("edid") or world,
               "edge": edge, "a": sa, "b": sb, **metrics,
               "edge_midpoint": [(ax + bx) / 2, (ay + by) / 2],
               "command": f"cow {snapshot.worlds[world].get('edid') or world} {a.record['x']} {a.record['y']}"}
        if kind == "texture":
            row["texture_records"] = {key: details.get(key, {"ltex": key, "unresolved": True}) for key in set(metrics["textures_a"] + metrics["textures_b"])}
        row["attribution"] = sorted({s["boundary_last_changed_by"] for s in (sa, sb) if s["boundary_last_changed_by"]})
        def component_value(cell, component):
            if component in cell.textures:
                return canonical_weights(cell.textures[component], palette)
            value = cell.geometry.get(component)
            return list(value) if value is not None else None
        signature_values = [metrics["heights_a"], metrics["heights_b"]] if kind == "corner" else [component_value(a, ca), component_value(b, cb)]
        row["boundary_signature"] = hashlib.sha256(json.dumps(signature_values, sort_keys=True).encode()).hexdigest()
        findings[identity] = row

    for (world, x, y), a in cells.items():
        if "NoLandscape" in (snapshot.worlds[world].get("flags") or ""):
            continue
        for dx, dy, da, db in ((1, 0, "E", "W"), (0, 1, "N", "S")):
            b = cells.get((world, x + dx, y + dy))
            if b is None:
                continue
            point = ((x + dx) * 4096 if dx else (x + .5) * 4096,
                     (y + dy) * 4096 if dy else (y + .5) * 4096)
            ha, hb = a.geometry.get("height:" + da), b.geometry.get("height:" + db)
            if (ha is None) != (hb is None):
                emit("missing_height", a, b, da, "height:" + da, "height:" + db,
                     {"reason_a": "missing/deleted LAND" if not a.land or a.land["deleted"] else "no VHGT" if ha is None else None,
                      "reason_b": "missing/deleted LAND" if not b.land or b.land["deleted"] else "no VHGT" if hb is None else None}, *point, *point)
            if ha is not None and hb is not None:
                differences = [abs(u - v) for u, v in zip(ha, hb)]
                if max(differences) > height_epsilon:
                    emit("height", a, b, da, "height:" + da, "height:" + db,
                         {"max_height_difference": max(differences), "vertices": [i for i, d in enumerate(differences) if d > height_epsilon],
                          "worst_sample": differences.index(max(differences)), "heights_a": ha, "heights_b": hb}, *point, *point)
            for component, kind in (("normals", "normal"), ("colors", "color")):
                va, vb = a.geometry.get(component + ":" + da), b.geometry.get(component + ":" + db)
                if (va is None) != (vb is None):
                    emit(kind, a, b, da, component + ":" + da, component + ":" + db,
                         {"missing_data_a": va is None, "missing_data_b": vb is None}, *point, *point)
                mismatch = compare_vectors(a.geometry.get(component + ":" + da), b.geometry.get(component + ":" + db), component == "normals")
                if mismatch:
                    emit(kind, a, b, da, component + ":" + da, component + ":" + db,
                         {"max_angle_degrees" if kind == "normal" else "max_channel_difference": mismatch[0], "vertices": mismatch[1]}, *point, *point)
            # Each cell edge has two separate 17-vertex quadrant edges. Their common center is tested on both sides.
            for qa, qb in (((1, 0), (3, 2)) if dx else ((2, 0), (3, 1))):
                ca, cb = f"{qa}:{da}", f"{qb}:{db}"
                if ca not in a.textures or cb not in b.textures:
                    continue
                mismatch = compare_textures(a.textures[ca], b.textures[cb], palette, threshold)
                if mismatch:
                    emit("texture", a, b, f"{da}:q{qa}-q{qb}", ca, cb, mismatch, *point, *point)
        for qa, qb, da, db in ((0, 1, "E", "W"), (2, 3, "E", "W"), (0, 2, "N", "S"), (1, 3, "N", "S")):
            ca, cb = f"{qa}:{da}", f"{qb}:{db}"
            if ca not in a.textures or cb not in a.textures:
                continue
            mismatch = compare_textures(a.textures[ca], a.textures[cb], palette, threshold)
            if mismatch:
                px = (x * 4096 + 2048) if da == "E" else (x * 4096 + (qa % 2) * 2048 + 1024)
                py = (y * 4096 + 2048) if da == "N" else (y * 4096 + (qa // 2) * 2048 + 1024)
                emit("texture", a, a, f"internal:q{qa}-q{qb}", ca, cb, mismatch, px, py, px, py)
        # Diagonal-only joins can disagree even when the two orthogonal neighbours have no LAND.
        for dx, ia, ib, da, db in ((1, 32, 0, "N", "S"), (-1, 0, 32, "N", "S")):
            b = cells.get((world, x + dx, y + 1))
            ha = a.geometry.get("height:" + da)
            hb = b.geometry.get("height:" + db) if b else None
            if ha is not None and hb is not None and abs(ha[ia] - hb[ib]) > height_epsilon:
                px, py = (x + (dx == 1)) * 4096, (y + 1) * 4096
                emit("corner", a, b, "NE" if dx == 1 else "NW", "height:" + da, "height:" + db,
                     {"max_height_difference": abs(ha[ia] - hb[ib]), "heights_a": [ha[ia]], "heights_b": [hb[ib]]}, px, py, px, py)
    return findings


def terrain_identity(row):
    worlds = {row["a"]["terrain_world"], row["b"]["terrain_world"]}
    owner = next(iter(worlds)) if len(worlds) == 1 else row["world_key"]
    return owner + "|" + row["id"].split("|", 1)[1]


def classify(current, original, vanilla, original_vanilla):
    old_by_terrain = {terrain_identity(row): row for row in original.values()}
    vanilla_by_terrain = {terrain_identity(row): row for row in vanilla.values()}
    original_vanilla_terrain = {terrain_identity(row) for row in original_vanilla.values()}
    current_terrain = {terrain_identity(row) for row in current.values()}
    for row in current.values():
        identity = terrain_identity(row)
        row["terrain_edge_id"] = identity
        old = old_by_terrain.get(identity)
        base = vanilla_by_terrain.get(identity)
        row["relative_to_1_5_3"] = "inherited" if old else "new"
        row["vanilla"] = ("vanilla seam unchanged" if row["boundary_signature"] == base["boundary_signature"]
                          else "modified vanilla seam") if base else "introduced by non-vanilla content"
        row["changed_from_1_5_3"] = bool(old and row["boundary_signature"] != old["boundary_signature"])
        row["vanilla_1_5_3"] = identity in original_vanilla_terrain
        if old:
            metric = next((name for name in ("max_height_difference", "max_weight_difference", "max_angle_degrees", "max_channel_difference") if name in row), None)
            row["original_metric"] = old.get(metric) if metric else None
            row["original_winners"] = [old["a"]["winner"], old["b"]["winner"]]
    return [{**row, "relative_to_1_5_3": "fixed"} for row in original.values() if terrain_identity(row) not in current_terrain]


def explain_new_heights(findings, exports):
    gaps = [row for row in findings.values() if row["kind"] == "height" and row["relative_to_1_5_3"] == "new"]
    if not gaps:
        return
    targets = {side["terrain_cell_key"] for row in gaps for side in (row["a"], row["b"])}
    versions = {}
    for label in ("original", "vanilla-classic"):
        chosen = {}
        with gzip.open(exports[label], "rt", encoding="utf-8-sig") as stream:
            for line in stream:
                record = json.loads(line)
                if record["kind"] != "cell" or record["key"] not in targets or not record.get("land"):
                    continue
                land = record["land"]
                chosen[record["key"]] = (decode_vhgt(land["offset"], base64.b64decode(land["gradients"])), record["plugin"]) if not land["deleted"] and land["gradients"] else None
        versions[label] = chosen
    for row in gaps:
        direction = row["edge"]
        opposite = {"E": "W", "N": "S"}[direction]
        evidence = {}
        for label, records in versions.items():
            sides = []
            for side, edge in ((row["a"], direction), (row["b"], opposite)):
                version = records.get(side["terrain_cell_key"])
                sides.append({"winner": version[1], "heights": [version[0][y * 33 + x] for x, y in DIRECTIONS[edge]]} if version else None)
            evidence[label] = sides
        row["height_version_evidence"] = evidence
        old, vanilla = evidence["original"], evidence["vanilla-classic"]
        if not all(old + vanilla):
            continue
        if old[0]["heights"] != old[1]["heights"] or vanilla[0]["heights"] != vanilla[1]["heights"]:
            continue
        for stale, changed in (("a", "b"), ("b", "a")):
            i, j = (0, 1) if stale == "a" else (1, 0)
            if list(row["heights_" + stale]) == old[i]["heights"] and list(row["heights_" + changed]) == vanilla[j]["heights"] and old[i]["heights"] != vanilla[j]["heights"]:
                row["stale_height_side"] = stale
                row["regression_explanation"] = (
                    f"{row[stale]['winner']} retains the matching 1.5.3 edge heights. "
                    f"{row[changed]['winner']} now has the matching Classic official-master heights. "
                    "Both versions match within their own baselines, but their mixed edge does not. "
                    "Prefer updating the stale override's edge to the current official heights, subject to area ownership and object-placement review.")


def prioritize(findings, snapshot):
    markers = defaultdict(list)
    for marker in snapshot.markers.values():
        if not marker["deleted"] and marker.get("type") and marker["x"] is not None:
            markers[marker["world"]].append(marker)
    for row in findings.values():
        px, py = row["edge_midpoint"]
        nearest = sorted(markers[row["world_key"]], key=lambda m: (m["x"] - px) ** 2 + (m["y"] - py) ** 2)[:3]
        row["nearest_markers"] = [{"name": m.get("name") or m.get("edid") or m["key"], "type": m["type"],
                                    "distance_units": round(math.hypot(m["x"] - px, m["y"] - py)), "plugin": m["plugin"]} for m in nearest]
        locations = [snapshot.locations.get(s["location"]) for s in (row["a"], row["b"])]
        row["locations"] = [{"name": loc.get("name") or loc.get("edid") or loc["key"],
                             "keywords": [snapshot.keywords.get(k, {}).get("edid") or k for k in loc.get("keywords") or []]} for loc in locations if loc]
        settlements = [m for m in markers[row["world_key"]] if any(word in m["type"].lower() for word in ("city", "town", "settlement"))]
        nearest_settlement = min(settlements, key=lambda m: (m["x"] - px) ** 2 + (m["y"] - py) ** 2, default=None)
        row["nearest_settlement"] = ({"name": nearest_settlement.get("name") or nearest_settlement.get("edid"),
                                      "distance_units": round(math.hypot(nearest_settlement["x"] - px, nearest_settlement["y"] - py))}
                                     if nearest_settlement else None)
        settlement = bool(row["nearest_settlement"] and row["nearest_settlement"]["distance_units"] <= 8192)
        settlement = settlement or any(k in ("LocTypeCity", "LocTypeTown", "LocTypeSettlement") for loc in row["locations"] for k in loc["keywords"])
        near = bool(nearest and row["nearest_markers"][0]["distance_units"] <= 4096)
        row["visibility_priority"] = "settlement" if settlement else "mapped quest/dungeon area" if near else "location area" if row["locations"] else "unmapped terrain"
        row["visibility_rank"] = 3 if settlement else 2 if near else 1 if row["locations"] else 0
        if row["kind"] == "height" and row["edge"] in ("E", "N"):
            owner = row["world_key"].split(":", 1)[-1]
            named = [s["boundary_last_changed_by"] for s in (row["a"], row["b"])]
            source = next((i for i, name in enumerate(named) if name == owner and owner not in BASE_MASTERS), None)
            reason = "The worldspace's originating plugin changed this side."
            if row.get("stale_height_side"):
                source = 1 if row["stale_height_side"] == "a" else 0
                reason = "The other side forwards matching 1.5.3 heights against a changed official-master edge. Prefer the current official edge, subject to area ownership review."
            if source is None:
                modified = [i for i, name in enumerate(named) if name and name not in BASE_MASTERS]
                source = modified[0] if len(modified) == 1 else None
                reason = "Only this side has a non-vanilla boundary author; confirm that mod owns the area."
            if source is not None:
                authority, target = (row["a"], row["b"]) if source == 0 else (row["b"], row["a"])
                opposite = {"E": "W", "N": "S"}[row["edge"]]
                row["patch_proposal"] = {"needs_curator_review": True, "reason": reason, "operation": {
                    "mode": "edge", "world": authority["terrain_world"], "sourceCell": authority["terrain_cell_key"],
                    "targetCell": target["terrain_cell_key"], "sourceEdge": row["edge"] if source == 0 else opposite,
                    "targetEdge": opposite if source == 0 else row["edge"]}}
        row["fix_routes"] = [
            "The optional --patch-plan builder stages geometry-only edge matches or complete vanilla LAND forwards under .scratch. It never installs a plugin. Creation Kit normal regeneration and texture repainting remain required before installation.",
            "Stage an edge-matching patch in .scratch only after choosing the area-owning side. Match the edge and all shared corners; regenerate normals. Repaint both texture strips if their palettes differ.",
            "Consider forwarding the cleaned vanilla LAND only when neither area's mod requires its terrain changes. Preserve CELL children and validate placed objects/navmesh."
        ]
    def rank(row):
        visible = row["visibility_rank"] >= 2
        modded = row.get("vanilla") != "vanilla seam unchanged"
        geometry = row["kind"] in ("height", "corner")
        if visible and modded and geometry:
            tier = 0
        elif visible and modded and row["kind"] == "texture":
            tier = 1
        elif visible and geometry:
            tier = 2
        elif visible and row["kind"] == "missing_height":
            tier = 3
        elif visible and row["kind"] == "texture":
            tier = 4
        elif visible:
            tier = 5
        else:
            tier = 6
        severity = {"height": 5, "corner": 4, "missing_height": 3, "texture": 2, "normal": 1, "color": 0}[row["kind"]]
        magnitude = row.get("max_height_difference", row.get("max_weight_difference", row.get("max_angle_degrees", row.get("max_channel_difference", 0))))
        row["review_tier"] = tier
        return (tier, -(row.get("relative_to_1_5_3") == "new"), -row["visibility_rank"], -severity, -magnitude, row["id"])
    return sorted(findings.values(), key=rank)


def export(paths, name, out, reuse):
    manifest = {"extractor_sha256": digest(PROJECT.with_suffix(".cs")),
                "plugins": [{"path": relative(p), "sha256": digest(p)} for p in paths]}
    plan = out / f"{name}-plan.json"
    exported = out / f"{name}.jsonl.gz"
    pin = out / f"{name}-inputs.json"
    if not (reuse and exported.exists() and pin.exists() and json.loads(pin.read_text()) == manifest):
        plan.write_text(json.dumps([str(p) for p in paths]), encoding="utf-8")
        with (out / f"{name}-export.log").open("w", encoding="utf-8") as log:
            subprocess.run(["dotnet", str(DLL), str(plan), str(exported)], check=True, stdout=log, stderr=subprocess.STDOUT)
        if any(digest(path) != entry["sha256"] for path, entry in zip(paths, manifest["plugins"])):
            raise RuntimeError(f"An input plugin changed while exporting {name}; the output is not a consistent snapshot")
        pin.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return exported, manifest


def write_report(out, result):
    (out / "report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# LAND seam audit", "", "Find player-visible terrain gaps and texture seams without changing either instance.", "",
             "## Counts", "", "```json", json.dumps(result["counts"], indent=2), "```", "", "## Top 30", "",
             "The shortlist prioritizes non-vanilla geometry near mapped areas, then texture candidates near settlements. New findings precede inherited findings in each group. Unchanged vanilla gaps, missing-data warnings and lighting seams remain below them. These are offline candidates, not screenshot-confirmed defects.", "",
             "| Rank | Kind | World and cells | Maximum mismatch | 1.5.3 | Winners and boundary authors | Nearby marker | Teleport |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for i, row in enumerate(result["top30"], 1):
        magnitude = (f"{row['max_height_difference']:g} units" if "max_height_difference" in row else f"{row['max_weight_difference']:.3f} weight" if "max_weight_difference" in row else f"{row.get('max_angle_degrees', row.get('max_channel_difference', 0)):.2f}")
        winners = "; ".join(f"{s['winner']} [changed by {s['boundary_last_changed_by']}]" for s in (row["a"], row["b"]))
        marker = row["nearest_markers"][0] if row["nearest_markers"] else None
        near = f"{marker['name']} ({marker['distance_units']} units)" if marker else "none"
        lines.append(f"| {i} | {row['kind']} {row['edge']} | {row['world']} {row['a']['cell']} / {row['b']['cell']} | {magnitude} | {row['relative_to_1_5_3']} | {winners} | {near} | `{row['command']}` |")
    for row in result["findings"]:
        if row.get("regression_explanation"):
            lines += ["", f"New height regression at `{row['command']}`. " + row["regression_explanation"], ""]
    lines += ["", "## Geometry ranked by gap", "", "The JSON contains every edge, diagonal corner, full height samples, texture identities, override histories, baseline classifications, and the original-only fixed findings.", "",
              "| World and cells | Edge | Maximum gap | Winners |", "| --- | --- | --- | --- |"]
    for row in sorted((r for r in result["findings"] if r["kind"] in ("height", "corner")), key=lambda r: -r["max_height_difference"])[:30]:
        lines.append(f"| {row['world']} {row['a']['cell']} / {row['b']['cell']} | {row['edge']} | {row['max_height_difference']:g} units | {row['a']['winner']} / {row['b']['winner']} |")
    lines += ["", "## Texture candidates", "", "| World and cells | Edge | Weight delta | 1.5.3 | LTEX to TXST EditorIDs | Teleport |",
              "| --- | --- | --- | --- | --- | --- |"]
    for row in [r for r in result["findings"] if r["kind"] == "texture"][:30]:
        textures = "; ".join(f"{t['ltex']} to {t.get('txst', 'unresolved')}" for t in row["texture_records"].values())
        lines.append(f"| {row['world']} {row['a']['cell']} / {row['b']['cell']} | {row['edge']} | {row['max_weight_difference']:.3f} | {row['relative_to_1_5_3']} | {textures} | `{row['command']}` |")
    lines += ["", "## Method and limits", "", *["- " + line for line in result["method"]], "", "## Fix routes", "",
              "No plugin or instance file was changed. The report is a proposal, not permission to flatten terrain.", "",
              "Choose the side whose mod owns the area from the boundary authors, CELL location and map-marker evidence. Do not choose the later loader automatically.",
              "Stage a patch that matches the edge and its shared corner vertices to that side. Regenerate normals and blend texture weights across a strip, not just one vertex row. Recheck object placement and navmesh.",
              "A vanilla LAND forward is suitable only where both neighbours should retain vanilla terrain. It can bury the owning mod's objects and must not replace unrelated CELL children.", "",
              "The optional builder accepts selected operations from `patch-proposals.json`. Every proposed owner is an inference that requires curator review. Save selected operation objects under an `operations` array, then run `python tools/audit/landscape_seams.py --patch-plan <selected.json>`. The default output is `.scratch/landscape-audit/Landscape Edge Proposals.esp`. It copies only the selected CELL and LAND records, never placed-reference or navmesh child groups. Geometry patches reject unrepresentable signed-byte gradients and contradictory corner assignments. Regenerate normals, repaint textures and rerun the audit before considering installation.", "",
              "## Rerun", "", "```text", "python tools/audit/landscape_seams.py --reuse-export", "python -m unittest discover -s tools/audit -p test_landscape_seams.py", "```", "",
              "## Sources", "", "- https://en.uesp.net/wiki/Skyrim_Mod:Mod_File_Format/LAND", "- https://github.com/Mutagen-Modding/Mutagen/blob/0.53.1/Mutagen.Bethesda.Skyrim/Records/Major%20Records/Landscape.xml",
              "- https://github.com/community-shaders/skyrim-community-shaders/blob/dev/src/EngineFixes/LandscapeSeamsFix.cpp", ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", type=Path, default=ROOT / "MO2")
    parser.add_argument("--original", type=Path, default=ROOT / "lanes/original")
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/landscape-audit")
    parser.add_argument("--texture-threshold", type=float, default=0.15)
    parser.add_argument("--height-epsilon", type=float, default=0.001)
    parser.add_argument("--reuse-export", action="store_true", help="Reuse exports only when every input SHA-256 matches")
    parser.add_argument("--overlay", type=Path, action="append", default=[],
                        help="Append a staged plugin after the active load order; never install it")
    parser.add_argument("--patch-plan", type=Path, help="Explicit JSON operations; stage an edge-match or vanilla-forward plugin, never install it")
    parser.add_argument("--patch-name", default="Landscape Edge Proposals.esp")
    args = parser.parse_args()
    args.out = args.out.resolve()
    if not args.out.is_relative_to((ROOT / ".scratch").resolve()):
        parser.error("Outputs must stay under the repository .scratch directory")
    if not 0 < args.texture_threshold < 1 or args.height_epsilon < 0:
        parser.error("Texture threshold must be between zero and one; height epsilon must be nonnegative")
    args.out.mkdir(parents=True, exist_ok=True)
    subprocess.run(["dotnet", "build", str(PROJECT), "--nologo", "-v", "quiet"], check=True)
    current_paths = release(args.instance.resolve(), args.profile)
    current_paths.extend(path.resolve(strict=True) for path in args.overlay)
    if args.patch_plan:
        if Path(args.patch_name).name != args.patch_name or Path(args.patch_name).suffix.lower() != ".esp":
            parser.error("--patch-name must be an ESP basename")
        requested = json.loads(args.patch_plan.read_text(encoding="utf-8-sig"))
        staged_plan = args.out / "selected-patch-plan.json"
        staged_plan.write_text(json.dumps({"paths": [str(p) for p in current_paths],
                                          "operations": requested["operations"]}, indent=2), encoding="utf-8")
        subprocess.run(["dotnet", str(DLL), "--build-patch", str(staged_plan),
                        str(args.out / args.patch_name)], check=True)
        return
    original_paths = release(args.original.resolve(), args.profile)
    names = {"classic": current_paths, "original": original_paths,
             "vanilla-classic": [p for p in current_paths if p.name in BASE_MASTERS],
             "vanilla-original": [p for p in original_paths if p.name in BASE_MASTERS]}
    all_findings, coverage, inputs = {}, {}, {}
    current_snapshot = None
    for name, paths in names.items():
        exported, inputs[name] = export(paths, name, args.out, args.reuse_export)
        snapshot = Snapshot.load(exported)
        all_findings[name] = audit(snapshot, args.texture_threshold, args.height_epsilon)
        with gzip.open(args.out / f"{name}-findings.json.gz", "wt", encoding="utf-8") as stream:
            json.dump(all_findings[name], stream)
        coordinates = snapshot.coordinates()
        coverage[name] = {"plugins": len(paths), "worldspaces": len(snapshot.worlds), "exterior_cells": len(coordinates),
                          "winning_land": sum(c.land is not None and not c.land["deleted"] for c in coordinates.values()),
                          "cells_with_height": sum(c.geometry.get("height:W") is not None for c in coordinates.values()),
                          "cells_with_six_or_more_alpha_layers": sum(c.land is not None and c.land.get("max_alpha_layers", 0) >= 6 for c in coordinates.values()),
                          "exported_overrides": dict(snapshot.rows),
                          "parent_land_worlds": [w for w in snapshot.worlds.values() if "Land" in (w.get("parentFlags") or "")]}
        if name == "classic":
            current_snapshot = snapshot
        else:
            del snapshot
            gc.collect()
    current = all_findings["classic"]
    fixed = classify(current, all_findings["original"], all_findings["vanilla-classic"], all_findings["vanilla-original"])
    explain_new_heights(current, {name: args.out / f"{name}.jsonl.gz" for name in names})
    ordered = prioritize(current, current_snapshot)
    result = {"schema": 1, "profile": args.profile, "thresholds": {"texture_weight": args.texture_threshold, "height_units": args.height_epsilon},
              "coverage": coverage, "inputs": inputs,
              "counts": {"classic": dict(Counter(r["kind"] for r in current.values())),
                         "original": dict(Counter(r["kind"] for r in all_findings["original"].values())),
                         "relative_to_1_5_3": dict(Counter(r["relative_to_1_5_3"] for r in [*current.values(), *fixed])),
                         "classic_vanilla": dict(Counter(r["vanilla"] for r in current.values()))},
              "counts_by_kind_and_baseline": {
                  kind: dict(Counter(row["relative_to_1_5_3"] for row in [*current.values(), *fixed] if row["kind"] == kind))
                  for kind in ("height", "corner", "missing_height", "texture", "normal", "color")},
              "unique_terrain_findings_by_kind": {
                  kind: len({terrain_identity(row) for row in current.values() if row["kind"] == kind})
                  for kind in ("height", "corner", "missing_height", "texture", "normal", "color")},
              "top30": ordered[:30], "findings": ordered, "fixed_relative_to_1_5_3": fixed,
              "method": [
                  "Mutagen 0.53.1 reads every active plugin from each profile's resolved MO2 providers. LAND child winners are independent of CELL winners. Inputs are SHA-256 pinned.",
                  "VHGT is decoded as signed row-major gradients plus its offset, multiplied by eight. Both row endpoints and diagonal shared corners are checked. Normals are signed bytes and compared by angle; VCLR uses maximum RGB channel difference.",
                  "All four quadrant edges use 17 shared vertices. Alpha weights are independent VTXT opacities; the base gets max(0, 1 minus alpha sum), then weights are normalized. Missing BTXT uses the engine dirt02 default. Weights use stored floats, not renderer byte quantization. Candidates near the configured threshold can change classification after quantization.",
                  "Texture comparisons combine duplicate LTEX layers and collapse TXSTs with identical diffuse and normal paths. JSON lists the LTEX and TXST EditorIDs and winning providers. Asset pixel contents and shader/ENB effects are not inspected.",
                  "Coverage lists cells with six or more alpha layers. The engine's six-texture-per-quadrant budget can omit material slots. Those cells need a renderer check before interpreting the record-weight mismatch as a visible texture seam.",
                  "New/inherited/fixed compares the terrain-owning world FormKey, coordinates, edge and kind. A new DynDOLOD child CELL that borrows an existing parent seam is inherited, not a terrain regression. Inherited means the edge was already flagged, not that its numeric gap or texture pair is identical. Original magnitudes and winners remain in JSON.",
                  "Vanilla comparison distinguishes unchanged signatures, modified pre-existing seams, and edges absent from the official-master baseline. The original vanilla baseline is audited separately.",
                  "Boundary attribution names the plugin that last changed that exact component on that edge, rather than blaming a later identical forward. Texture details separately retain the last LTEX texture-link author and TXST path author. LAND history retains every provider. It identifies contributors, not proof of an author's intent.",
                  "Missing LAND/VHGT is a coverage warning, not proof of a visible hole. Empty ocean cells, intentional world edges, parent-world terrain, water, buildings and meshes can hide candidates. No missing infinitely adjacent CELLs are invented.",
                  "Priority uses nearby map markers and CELL location data, not a road graph or quest reachability. Every candidate needs later in-game screenshots. No game or MO2 was launched."
              ]}
    write_report(args.out, result)
    proposals = [{"finding": row["id"], **row["patch_proposal"]} for row in ordered if row.get("patch_proposal")]
    (args.out / "patch-proposals.json").write_text(json.dumps(proposals, indent=2), encoding="utf-8")
    print(json.dumps({"counts": result["counts"], "coverage": coverage, "report": relative(args.out / "report.md")}, indent=2))


if __name__ == "__main__":
    main()
