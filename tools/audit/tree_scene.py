"""Export compact, case-local review scenes from the tree audit's winning geometry."""
from __future__ import annotations

from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import tempfile
import urllib.request

import numpy as np

import tree_clipping as audit
from landscape_seams import ROOT

THREE_VERSION = "0.160.1"
THREE_URL = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/build/three.module.js"
THREE_SHA256 = "76dea8151bc9352aef3528b4262e249b2604f62543828328db978d060d61a495"
ORBIT_URL = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/examples/jsm/controls/OrbitControls.js"
ORBIT_SHA256 = "7aa4372a5ec60b49988edde81014c7361740a57962d032003ca33301c1f4edd5"
MARGIN = 512.
TREE_TRIANGLES = 16000
CANOPY_TRIANGLES = 4000
OBJECT_TRIANGLES = 2048
EMPTY = np.empty((0, 3, 3))


def three_module() -> Path:
    """Cache the self-contained ES module; verify both downloads and cache hits."""
    return _module("three.module.js", THREE_URL, THREE_SHA256)


def orbit_module() -> Path:
    """Cache unmodified OrbitControls for the same pinned three.js release."""
    return _module("OrbitControls.js", ORBIT_URL, ORBIT_SHA256)


def _module(name, url, sha256):
    target = ROOT / ".scratch/vendor/three" / THREE_VERSION / name
    if target.is_file():
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ValueError(f"Cached {name} differs from the pinned release")
        return target
    data = urllib.request.urlopen(url, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"Downloaded {name} differs from the pinned release")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _load_audit(out):
    source = next((folder for folder in (out, out.parent, ROOT / ".scratch/clipping")
                   if (folder / "record-snapshot.json.gz").is_file()), None)
    if source is None:
        raise FileNotFoundError("Run the tree clipping audit before building review scenes")
    paths = audit.release(audit.MO2, "1. Elder Souls")
    stamp = json.loads((source / "record-inputs.json").read_text(encoding="utf-8"))
    report = json.loads((source / "report.json").read_text(encoding="utf-8"))
    if stamp != report["inputs"]:
        raise ValueError("Tree audit report and record snapshot have different inputs")
    pinned_paths = [ROOT / row["path"] for row in report["inputs"]["plugins"]]
    for row, path in zip(report["inputs"]["plugins"], pinned_paths):
        if audit.digest(path) != row["sha256"]:
            raise ValueError(f"Source plugin changed since the audit: {row['path']}")
    with gzip.open(source / "record-snapshot.json.gz", "rt", encoding="utf-8") as stream:
        state = json.load(stream)
    audit.source_placements(state, pinned_paths)
    assets = audit.Assets(audit.MO2, "1. Elder Souls", paths)
    geometry = audit.Geometry(assets, source)
    return state, geometry, report["asset_inputs"]


def _clip(triangles, low, high):
    """Clip triangles to an XY square, retaining the original interpolated Z."""
    triangles = np.asarray(triangles, dtype=float).reshape(-1, 3, 3)
    if not len(triangles):
        return EMPTY
    keep = np.all(triangles[:, :, :2].max(axis=1) >= low, axis=1) & np.all(triangles[:, :, :2].min(axis=1) <= high, axis=1)
    triangles = triangles[keep]
    complete = np.all((triangles[:, :, :2] >= low) & (triangles[:, :, :2] <= high), axis=(1, 2))
    pieces = [triangles[complete]]
    boundary = []
    for triangle in triangles[~complete]:
        polygon = list(triangle)
        for axis, edge, sign in ((0, low[0], 1), (0, high[0], -1), (1, low[1], 1), (1, high[1], -1)):
            clipped = []
            for a, b in zip(polygon, polygon[1:]+polygon[:1]):
                ina, inb = sign*(a[axis]-edge) >= 0, sign*(b[axis]-edge) >= 0
                if ina:
                    clipped.append(a)
                if ina != inb:
                    clipped.append(a+(b-a)*((edge-a[axis])/(b[axis]-a[axis])))
            polygon = clipped
            if not polygon:
                break
        boundary.extend([polygon[0], polygon[i], polygon[i+1]] for i in range(1, len(polygon)-1))
    if boundary:
        pieces.append(np.asarray(boundary))
    return np.concatenate(pieces)


def _nearest(point, triangles):
    """Return the closest point on a triangle mesh and its triangle index."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    ab, ac = b-a, c-a
    normal = np.cross(ab, ac)
    norm2 = np.sum(normal*normal, axis=1)
    projection = point-np.divide(np.sum((point-a)*normal, axis=1), norm2,
                               out=np.zeros_like(norm2), where=norm2 > 0)[:, None]*normal
    aa, bb, cc = np.sum(ab*ab, axis=1), np.sum(ab*ac, axis=1), np.sum(ac*ac, axis=1)
    ap = projection-a
    d, e = np.sum(ap*ab, axis=1), np.sum(ap*ac, axis=1)
    determinant = aa*cc-bb*bb
    u = np.divide(cc*d-bb*e, determinant, out=np.full_like(d, -1), where=determinant > 0)
    v = np.divide(aa*e-bb*d, determinant, out=np.full_like(e, -1), where=determinant > 0)
    points = [projection]
    distances = [np.where((u >= 0) & (v >= 0) & (u+v <= 1), np.sum((projection-point)**2, axis=1), np.inf)]
    for start, end in ((a, b), (b, c), (c, a)):
        direction = end-start
        length2 = np.sum(direction*direction, axis=1)
        t = np.divide(np.sum((point-start)*direction, axis=1), length2, out=np.zeros_like(length2), where=length2 > 0)
        closest = start+np.clip(t, 0, 1)[:, None]*direction
        points.append(closest)
        distances.append(np.sum((closest-point)**2, axis=1))
    part, index = np.unravel_index(np.argmin(distances), np.shape(distances))
    return points[part][index], index


def _root_point(anchor, triangles):
    """Choose a rendered point at the calibrated root height, nearest the reference."""
    intersections, valid = [], []
    for i in range(3):
        start, end = triangles[:, i], triangles[:, (i+1) % 3]
        dz = end[:, 2]-start[:, 2]
        t = np.divide(anchor[2]-start[:, 2], dz, out=np.zeros_like(dz), where=dz != 0)
        intersections.append(start+np.clip(t, 0, 1)[:, None]*(end-start))
        valid.append(((dz != 0) & (t >= 0) & (t <= 1)) | ((dz == 0) & (start[:, 2] == anchor[2])))
    candidates, distances = [], []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        start, end = intersections[i], intersections[j]
        direction = end-start
        length2 = np.sum(direction*direction, axis=1)
        t = np.divide(np.sum((anchor-start)*direction, axis=1), length2, out=np.zeros_like(length2), where=length2 > 0)
        closest = start+np.clip(t, 0, 1)[:, None]*direction
        candidates.append(closest)
        distances.append(np.where(valid[i] & valid[j], np.sum((closest-anchor)**2, axis=1), np.inf))
    part, index = np.unravel_index(np.argmin(distances), np.shape(distances))
    if np.isfinite(distances[part][index]):
        return candidates[part][index], index
    return _nearest(anchor, triangles)


def _pack(triangles, origin, limit, label, notes, protected=()):
    triangles = np.asarray(triangles, dtype=float).reshape(-1, 3, 3)
    if len(triangles) > limit:
        retain = {_nearest(np.asarray(point), triangles)[1] for point in protected}
        retain.update(np.linspace(0, len(triangles)-1, limit-len(retain), dtype=int).tolist())
        notes.append(f"{label}: capped {len(triangles)} triangles to {len(retain)}"+
                     ("; retained marker-adjacent triangles" if protected else ""))
        triangles = triangles[sorted(retain)]
    if not len(triangles):
        return {"positions": [], "indices": []}
    positions, indices = np.unique(np.round(triangles.reshape(-1, 3)-origin, 2), axis=0, return_inverse=True)
    return {"positions": positions.ravel().tolist(), "indices": indices.astype(int, copy=False).tolist()}


def _object_kind(base):
    text = ((base.get("edid") or "")+" "+(base.get("model") or "")).replace("\\", "/").casefold()
    if base["kind"] == "DOOR":
        return "door"
    if "road" in text or "bridge" in text:
        return "road"
    if "rock" in text or "boulder" in text:
        return "rock"
    if "architecture/" in text or "dungeons/" in text or "wayshrine" in text:
        return "building"
    return "other"


def _fix(case, origin):
    proposed = case.get("fix") or case.get("proposed_action")
    if isinstance(proposed, str):
        proposed = {"kind": proposed}
    if proposed is None:
        kind = case.get("list") or ("navcut" if case["kind"] == "navmesh obstruction" else "disable" if case.get("disable_candidate") else "none")
        proposed = {"kind": kind}
    kind = proposed["kind"]
    if kind not in {"disable", "move", "navcut", "none"}:
        raise ValueError(f"Unknown tree fix kind {kind!r}")
    position = proposed.get("position")
    if kind == "move" and position is None:
        position = origin-np.array([0, 0, case["delta_units"]])
    return {"kind": kind, "position": (np.asarray(position)-origin).tolist() if position is not None else None}


class _Scenes:
    def __init__(self, state, geometry, asset_inputs):
        self.state, self.geometry, self.asset_inputs = state, geometry, asset_inputs
        self.provenance = {}
        self.coords = audit.coordinates(state)
        self.objects = defaultdict(list)
        self.nav = defaultdict(list)
        for ref in state["refs"].values():
            base = state["bases"].get(ref["base"], {})
            if not ref.get("world") or ref["flags"] & 0x20 or audit.excluded_reference(ref) or ref["scale"] <= 0 or base.get("deleted"):
                continue
            if not base.get("model") or base.get("kind") not in audit.BASE_TYPES or not base.get("bounds"):
                continue
            if base.get("kind") == "STAT" and base.get("flags", 0) & 0x800000:
                continue
            bounds = np.asarray(base["bounds"]).reshape(2, 3)
            radius = float(np.linalg.norm(np.abs(bounds).max(axis=0))*ref["scale"])
            self.objects[ref["world"]].append((ref, radius))
        self.object_bounds = {world: (np.asarray([ref["position"][:2] for ref, _ in rows]),
                                      np.asarray([radius for _, radius in rows])[:, None])
                              for world, rows in self.objects.items()}
        for mesh in state["nav"].values():
            if mesh["triangles"]:
                vertices = np.asarray(mesh["vertices"], dtype=float)
                records = np.asarray(mesh["triangles"], dtype=int)
                triangles = vertices[records[(records[:, 6] & 8) == 0, :3]]
                if len(triangles):
                    self.nav[mesh["world"]].append((triangles[:, :, :2].min(axis=(0, 1)),
                                                   triangles[:, :, :2].max(axis=(0, 1)), triangles))

    def render(self, model, notes):
        mesh = self.geometry.load(model)
        if mesh is None:
            notes.append(f"{model}: unavailable render model")
            return None
        identity = model.replace("/", "\\").lower()
        if not identity.startswith("meshes\\"):
            identity = "meshes\\"+identity
        expected = self.asset_inputs.get(identity)
        actual = self.geometry.sources[identity]
        if expected is not None and actual["sha256"] != expected["sha256"]:
            raise ValueError(f"Winning mesh changed since the audit: {model}")
        self.provenance[model] = {"audited": expected is not None, "model": model, "sha256": actual["sha256"]}
        for shape in json.loads(str(mesh["scene_shapes"])):
            if shape["excluded"]:
                notes.append(f"{model}: omitted {shape['excluded']} shape {shape['name']}")
            elif shape["block"] == "BSLODTriShape":
                notes.append(f"{model}: {shape['name']} uses BSLODTriShape; retained all {shape['triangles']} audit triangles in its distance-fade partitions")
        return mesh

    def terrain(self, world, low, high):
        seen = set()
        while world and world not in seen:
            seen.add(world)
            parent = self.state["worlds"].get(world, {}).get("parent")
            if not parent:
                break
            world = parent
        pieces = []
        for cx in range(math.floor(low[0]/4096), math.floor(high[0]/4096)+1):
            for cy in range(math.floor(low[1]/4096), math.floor(high[1]/4096)+1):
                cell = self.coords.get((world, cx, cy))
                land = self.state["lands"].get(cell["key"]) if cell else None
                if not land or land.get("heights") is None:
                    continue
                heights = np.asarray(land["heights"]).reshape(33, 33)
                ix0, iy0 = np.clip(np.floor((low-np.array([cx, cy])*4096)/128).astype(int), 0, 31)
                ix1, iy1 = np.clip(np.floor((high-np.array([cx, cy])*4096)/128).astype(int), 0, 31)
                for iy in range(iy0, iy1+1):
                    for ix in range(ix0, ix1+1):
                        a, b, c, d = [np.array([cx*4096+x*128, cy*4096+y*128, heights[y, x]])
                                      for x, y in ((ix, iy), (ix+1, iy), (ix, iy+1), (ix+1, iy+1))]
                        pieces.extend(([a, b, d], [a, d, c]))
        return _clip(pieces, low, high)

    def build(self, case):
        ref = self.state["refs"][case["tree"]]
        if not np.allclose(ref["position"], case["tree_position"], rtol=0, atol=1e-5):
            raise ValueError(f"Finding {case['id']} no longer matches its audited placement")
        origin = np.asarray(ref["position"], dtype=float)
        notes = []
        base = self.state["bases"][ref["base"]]
        original = self.state["df_original"].get(ref["key"])
        subject = {"type": base["kind"], "edid": base.get("edid"), "name": base.get("name"), "model": base["model"],
                   "placement_source": case.get("placement_source", original["plugin"] if original is not None else ref["key"].split(":", 1)[1]),
                   "placement_winner": case.get("placement_winner", ref["plugin"])}
        mesh = self.render(base["model"], notes)
        if mesh is None or not self.provenance[base["model"]]["audited"]:
            raise ValueError(f"Tree {case['tree']} has no pinned render model")
        local_tree, local_canopy = mesh["scene_tree"], mesh["scene_canopy"]
        if not len(local_tree) and len(local_canopy):
            profile = self.geometry.trunk(base["model"])
            selected = np.zeros(len(local_canopy), dtype=bool)
            if profile is not None:
                dtype = np.dtype((np.void, local_canopy.dtype.itemsize*9))
                candidates = np.ascontiguousarray(local_canopy).reshape(-1, 9).view(dtype).ravel()
                stem = np.ascontiguousarray(profile["triangles"], dtype=local_canopy.dtype).reshape(-1, 9).view(dtype).ravel()
                selected = np.isin(candidates, stem)
            if selected.any():
                local_tree, local_canopy = local_canopy[selected], local_canopy[~selected]
                notes.append("Alpha-tested tree: separated the audit's inferred trunk triangles from canopy")
            else:
                local_tree, local_canopy = local_canopy, EMPTY
                notes.append("Alpha-tested reference has no separate audit stem; retained its full render geometry as the reviewed tree")
        tree = audit.transform(local_tree, ref)
        canopy = audit.transform(local_canopy, ref)
        visual = np.concatenate((tree, canopy))
        if not len(visual):
            raise ValueError(f"Tree {case['tree']} has no visible review geometry")
        minimum, maximum = visual[:, :, :2].min(axis=(0, 1)), visual[:, :, :2].max(axis=(0, 1))
        center = (minimum+maximum)/2
        radius = float((maximum-minimum).max()/2+MARGIN)
        low, high = center-radius, center+radius
        contacts = [np.asarray(point, dtype=float) for point in case.get("contact_points", [])]
        if case.get("contact_point") is not None:
            contacts.append(np.asarray(case["contact_point"], dtype=float))
        markers = [{"kind": "contact", "position": (point-origin).tolist(), "label": "Measured mesh intersection"} for point in contacts]
        protected = list(contacts)
        if case["kind"] in {"floating", "buried"}:
            height = case["terrain_height"]+case["delta_units"]
            root, _ = _root_point(np.array([*origin[:2], height]), tree if len(tree) else visual)
            at_height = np.isclose(root[2], height, atol=1e-5, rtol=0)
            protected.append(root)
            markers.extend((
                {"kind": "root", "position": (root-origin).tolist(),
                 "label": f"Calibrated root; audit gap {case['delta_units']:+.3f} units" if at_height else
                          f"Nearest rendered point; calibrated height outside mesh; audit gap {case['delta_units']:+.3f} units"},
                {"kind": "terrain", "position": [0., 0., case["terrain_height"]-origin[2]], "label": "Audited LAND height at the tree reference"}))
            notes.append("Terrain marker retains the audit's reference-position LAND sample; root marker is constrained to the actual render mesh")
            if not at_height:
                notes.append("Calibrated root height is outside the render mesh; root marker is the nearest rendered point, not the calibrated height")
        if case.get("footprint_center") is not None:
            markers.append({"kind": "footprint", "position": (np.asarray(case["footprint_center"])-origin).tolist(),
                            "label": "Audited trunk footprint estimate, not a measured mesh intersection"})
        objects = []
        positions, radii = self.object_bounds.get(ref["world"], (np.empty((0, 2)), np.empty((0, 1))))
        selected = np.flatnonzero(np.all(positions+radii >= low, axis=1) & np.all(positions-radii <= high, axis=1))
        for index in selected:
            other, _ = self.objects[ref["world"]][index]
            if other["key"] == ref["key"]:
                continue
            other_base = self.state["bases"][other["base"]]
            other_mesh = self.render(other_base["model"], notes)
            if other_mesh is None:
                continue
            triangles = audit.transform(np.concatenate((other_mesh["scene_tree"], other_mesh["scene_canopy"])), other)
            triangles = _clip(triangles, low, high)
            if not len(triangles):
                continue
            label = f"{other['key'].split(':', 1)[1]}:{other['key'].split(':', 1)[0]} {other_base.get('edid') or ''} {other_base['model']}"
            objects.append({"kind": _object_kind(other_base), "label": label, **self.provenance[other_base["model"]],
                            **_pack(triangles, origin, OBJECT_TRIANGLES, label, notes)})
        nav = [_clip(triangles, low, high) for nlow, nhigh, triangles in self.nav.get(ref["world"], [])
               if np.all(nhigh >= low) and np.all(nlow <= high)]
        terrain = self.terrain(ref["world"], low, high)
        return {"id": case["id"], "origin": origin.tolist(), "subject": subject,
                "tree": _pack(tree, origin, TREE_TRIANGLES, "tree", notes, protected),
                "canopy": _pack(canopy, origin, CANOPY_TRIANGLES, "canopy", notes, contacts),
                "terrain": _pack(terrain, origin, len(terrain), "terrain", notes), "objects": objects,
                "navmesh": _pack(np.concatenate(nav) if nav else EMPTY, origin, sum(map(len, nav)), "navmesh", notes),
                "contact": [(point-origin).tolist() for point in contacts], "markers": markers,
                "fix": _fix(case, origin), "notes": list(dict.fromkeys(notes))}


def build_scenes(out: Path, cases) -> dict[str, Path]:
    """Write out/scenes/<finding_id>.json using the validated audit snapshot."""
    out = Path(out)
    cases = list(cases)
    if not cases:
        return {}
    state, geometry, asset_inputs = _load_audit(out)
    scenes = _Scenes(state, geometry, asset_inputs)
    folder = out / "scenes"
    folder.mkdir(parents=True, exist_ok=True)
    result = {}
    for case in cases:
        identity = case["id"]
        if not identity or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in identity):
            raise ValueError(f"Unsafe finding id {identity!r}")
        target = folder / f"{identity}.json"
        scene = scenes.build(case)
        scene["contact"] = np.round(scene["contact"], 2).tolist()
        for marker in scene["markers"]:
            marker["position"] = np.round(marker["position"], 2).tolist()
        if scene["fix"]["position"] is not None:
            scene["fix"]["position"] = np.round(scene["fix"]["position"], 2).tolist()
        target.write_text(json.dumps(scene, separators=(",", ":"), ensure_ascii=False, allow_nan=False), encoding="utf-8")
        result[identity] = target
    return result
