"""Read terrain and border records without loading references or texture assets."""
from __future__ import annotations

from collections import defaultdict
import mmap
from pathlib import Path
import struct
import sys

import landscape_seams as seams

sys.path.insert(0, str(seams.ROOT / "tools/reconstruct"))
from esp_edit import Record


def records(path, wanted):
    """Yield selected raw records with their WRLD and CELL group labels."""
    with Path(path).open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        def walk(start, end, world=None, cell=None):
            while start < end:
                if start + 24 > end:
                    raise ValueError(f"Truncated record in {path} at {start}")
                tag = data[start:start + 4]
                size = struct.unpack_from("<I", data, start + 4)[0]
                stop = start + size if tag == b"GRUP" else start + 24 + size
                if stop > end or stop <= start:
                    raise ValueError(f"Invalid record size in {path} at {start}")
                if tag == b"GRUP":
                    label, kind = struct.unpack_from("<Ii", data, start + 8)
                    yield from walk(start + 24, stop, label if kind == 1 else world,
                                    label if kind == 6 else cell)
                elif tag in wanted:
                    yield Record(data[start:stop]), world, cell
                start = stop
        yield from walk(0, len(data))


class HeightSnapshot(seams.Snapshot):
    """Keep geometry, raw heights, water and borders; omit material weight grids."""
    def __init__(self):
        super().__init__()
        self.regions = {}
        self.full = {}
        self.curator_edges = {}
        self.plugins = []
        self.mod_names = {}

    def load_plugins(self, paths):
        paths = list(paths)
        self.mod_names.update((Path(path).name.casefold(), Path(path).name) for path in paths)
        for path in paths:
            path = Path(path)
            before_hash = seams.digest(path)
            masters = []
            curator = "Elder Souls - Patches" in path.parts or "General Patch" in path.name
            for record, world_id, cell_id in records(path, {b"TES4", b"WRLD", b"CELL", b"LAND", b"REGN"}):
                if record.type == "TES4":
                    masters = [self.mod_names.get(d.rstrip(b"\0").decode("cp1252").casefold(), d.rstrip(b"\0").decode("cp1252")) for t, d in record.subs if t == b"MAST"] + [path.name]
                    continue
                def key(fid):
                    if not fid:
                        return "Null"
                    return f"{fid & 0xFFFFFF:06X}:{masters[fid >> 24]}"
                identity = key(record.fid)
                plugin = path.name
                deleted = bool(record.flags & 0x20)
                if record.type == "REGN":
                    world = record.get(b"WNAM")
                    self.regions[identity] = {"key": identity, "plugin": plugin, "edid": record.text(b"EDID"),
                        "world": key(struct.unpack("<I", world)[0]) if world else "Null", "deleted": deleted,
                        "border": bool(record.flags & 0x40),
                        "polygons": [list(struct.iter_unpack("<ff", d)) for t, d in record.subs if t == b"RPLD"]}
                elif record.type == "WRLD":
                    parent = record.get(b"WNAM")
                    defaults = record.get(b"DNAM")
                    flags = record.get(b"DATA") or b"\0"
                    parent_flags = record.get(b"PNAM") or bytes(2)
                    self.consume({"kind": "world", "key": identity, "edid": record.text(b"EDID"), "plugin": plugin,
                        "deleted": deleted, "parent": key(struct.unpack("<I", parent)[0]) if parent else "Null",
                        "parentFlags": "UseLandData" if int.from_bytes(parent_flags, "little") & 1 else "",
                        "flags": "NoLandscape" if flags[0] & 0x10 else "",
                        "defaultWater": struct.unpack_from("<f", defaults, 4)[0] if defaults else None})
                elif record.type == "CELL" and world_id:
                    grid = record.get(b"XCLC")
                    flags = int.from_bytes(record.get(b"DATA") or bytes(2), "little")
                    water = record.get(b"XCLW")
                    previous = self.cells.get(identity)
                    row = {"kind": "cell", "key": identity, "world": key(world_id), "plugin": plugin,
                        "edid": record.text(b"EDID"), "deleted": deleted, "topCell": grid is None or bool(record.flags & 0x400),
                        "x": struct.unpack_from("<i", grid)[0] if grid else None,
                        "y": struct.unpack_from("<i", grid, 4)[0] if grid else None,
                        "location": "Null", "hasWater": bool(flags & 2),
                        "waterHeight": struct.unpack("<f", water)[0] if water else None}
                    if previous:
                        row["x"] = row["x"] if row["x"] is not None else previous.record["x"]
                        row["y"] = row["y"] if row["y"] is not None else previous.record["y"]
                        previous.record = row
                    else:
                        self.cells[identity] = seams.Cell(row)
                elif record.type == "LAND" and cell_id and key(cell_id) in self.cells:
                    owner = self.cells[key(cell_id)]
                    height = record.get(b"VHGT")
                    geometry = {}
                    if not deleted and height:
                        if len(height) != 1096:
                            raise ValueError(f"Invalid VHGT in {identity}")
                        values = seams.decode_vhgt(struct.unpack_from("<f", height)[0], height[4:1093])
                        self.full[identity] = values
                        for direction, points in seams.DIRECTIONS.items():
                            geometry["height:" + direction] = tuple(values[y * 33 + x] for x, y in points)
                    else:
                        self.full.pop(identity,None)
                    if not deleted:
                        for name, tag in (("normals", b"VNML"), ("colors", b"VCLR")):
                            values = record.get(tag)
                            if values is not None and len(values) != 3267:
                                raise ValueError(f"Invalid {tag} in {identity}")
                            for direction, points in seams.DIRECTIONS.items():
                                geometry[name + ":" + direction] = bytes(v for x, y in points for v in values[(y*33+x)*3:(y*33+x)*3+3]) if values else None
                    for component in geometry.keys() | owner.geometry.keys():
                        if geometry.get(component) != owner.geometry.get(component):
                            owner.authors[component] = plugin
                            if curator and component.startswith("height:") and owner.land:
                                self.curator_edges[(key(cell_id), component[-1])] = {"plugin": plugin,
                                    "before": owner.geometry.get(component), "after": geometry.get(component)}
                    owner.geometry = geometry
                    owner.land = {"key": identity, "deleted": deleted, "plugin": plugin, "flags": ""}
                    owner.history.append({"plugin": plugin, "land": identity, "deleted": deleted})
            if seams.digest(path) != before_hash:
                raise RuntimeError(f"Input changed during read: {path}")
            self.plugins.append({"path": seams.relative(path), "sha256": before_hash})
        return self


def point_in_polygon(x, y, polygon):
    inside = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[-1:] + polygon[:-1]):
        cross = (x-ax)*(by-ay) - (y-ay)*(bx-ax)
        if abs(cross) < .01 and min(ax, bx) <= x <= max(ax, bx) and min(ay, by) <= y <= max(ay, by):
            return True
        if (ay > y) != (by > y) and x < (bx-ax)*(y-ay)/(by-ay)+ax:
            inside = not inside
    return inside


def accessibility(row, snapshot, coordinates=None):
    """Classify each mismatching sample, never a midpoint or a marker radius."""
    world = snapshot.worlds[row["world_key"]]
    borders = [p for r in snapshot.regions.values() if r["world"] == row["world_key"] and r["border"] and not r["deleted"] for p in r["polygons"]]
    test = "test" in (world.get("edid") or "").lower()
    coords = coordinates if coordinates is not None else snapshot.coordinates()
    result = []
    for i in row["vertices"]:
        x, y = seams.DIRECTIONS[row["edge"]][i]
        px, py = row["a"]["cell"][0]*4096+x*128, row["a"]["cell"][1]*4096+y*128
        waters = []
        for side in (row["a"], row["b"]):
            cell = coords[row["world_key"], *side["cell"]]
            if cell.record.get("hasWater"):
                water = cell.record.get("waterHeight")
                if water is None or water < -2e9 or water > 1e30:
                    water = world.get("defaultWater")
                if water is not None:
                    waters.append(water)
        above = not waters or max(row["heights_a"][i], row["heights_b"][i]) > max(waters)
        within = not borders or any(point_in_polygon(px, py, p) for p in borders)
        state = "test world" if test else "outside border" if not within else "underwater" if not above else "reachable candidate"
        result.append({"sample": i, "state": state, "position": [px, py], "water": max(waters) if waters else None})
    counts = defaultdict(int)
    for sample in result:
        counts[sample["state"]] += 1
    return {"status": "reachable candidate" if counts["reachable candidate"] else "unreachable",
            "sample_states": dict(counts), "samples": result, "border_polygons": len(borders),
            "limits": "Exterior, above water and inside REGN borders. Mesh occlusion, cliffs, quests and collision are not proven offline."}
