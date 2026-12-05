"""SSE render-mesh geometry for the read-only tree audit (PyNifly V30.4.0)."""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import io
import json
from pathlib import Path
import math
import re
from itertools import chain
import sys
import urllib.request
import zipfile

import numpy as np

READER_VERSION = "V30.4.0"
READER_URL = f"https://github.com/BadDogSkyrim/PyNifly/releases/download/{READER_VERSION}/io_scene_nifly.zip"
READER_SHA256 = "7156102c73009c6e0199664892498e8b264aa0f48e96f60a7e10a29f81068d14"
DLL_SHA256 = "bdd87b58fd418a22825c775dad9e638974267967175b18b039a0194cc9cba0f2"


def rotation(angles):
    """Match NiMatrix3::SetEulerAnglesXYZ: clockwise Z, Y, X on column vectors."""
    x, y, z = -np.asarray(angles, dtype=float)
    sx, sy, sz = np.sin([x, y, z])
    cx, cy, cz = np.cos([x, y, z])
    return np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])


def transform(points, ref):
    return np.asarray(points) @ rotation(ref["rotation"]).T * ref["scale"] + ref["position"]


def obb(ref, bounds):
    bounds = np.asarray(bounds, dtype=float).reshape(2, 3)
    axes = rotation(ref["rotation"])
    center = transform(bounds.mean(axis=0), ref)
    half = (bounds[1] - bounds[0]) * ref["scale"] / 2
    return center, axes, half


def obb_overlap(a, b):
    ca, aa, ha = a
    cb, ab, hb = b
    for axis in chain(aa.T, ab.T, (np.cross(x, y) for x in aa.T for y in ab.T)):
        if np.linalg.norm(axis) < 1e-8:
            continue
        if abs(np.dot(cb-ca, axis)) > np.sum(ha * np.abs(aa.T @ axis)) + np.sum(hb * np.abs(ab.T @ axis)) + 1e-5:
            return False
    return True


def box_aabb(box):
    center, axes, half = box
    extent = np.abs(axes) @ half
    return center-extent, center+extent


def segment_hits(starts, ends, triangles):
    """One segment against each corresponding triangle, including endpoint hits."""
    d = ends-starts
    e1, e2 = triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0]
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    valid = np.abs(det) > 1e-9
    inv = np.divide(1., det, out=np.zeros_like(det), where=valid)
    t = starts-triangles[:, 0]
    u = np.einsum("ij,ij->i", t, p)*inv
    q = np.cross(t, e1)
    v = np.einsum("ij,ij->i", d, q)*inv
    distance = np.einsum("ij,ij->i", e2, q)*inv
    return valid & (u >= -1e-7) & (v >= -1e-7) & (u+v <= 1+1e-7) & (distance >= -1e-7) & (distance <= 1+1e-7), distance


def inside(point, triangles, bounds=None):
    low, high = bounds if bounds is not None else (triangles.min(axis=1), triangles.max(axis=1))
    if np.any(point < low.min(axis=0)-1e-6) or np.any(point > high.max(axis=0)+1e-6):
        return False
    for direction in ([1, .137, .071], [.113, 1, .091], [.089, .151, 1]):
        direction = np.asarray(direction)
        near, far = (low-point)/direction, (high-point)/direction
        entry, exit_ = np.minimum(near, far).max(axis=1), np.maximum(near, far).min(axis=1)
        selected = triangles[(exit_ >= np.maximum(entry, 0)) & (entry <= 1e7)]
        if not len(selected):
            return False
        end = np.asarray(point) + direction*1e7
        hit, distances = segment_hits(np.broadcast_to(point, (len(selected), 3)), np.broadcast_to(end, (len(selected), 3)), selected)
        unique = np.unique(np.round(distances[hit]*1e7, 4))
        if len(unique) % 2 == 0:
            return False
    return True


def mesh_intersection(tree, building):
    """Return real surface crossings or three-ray interior containment, not box overlap."""
    if not len(tree) or not len(building):
        return None
    tlo, thi = tree.min(axis=(0, 1)), tree.max(axis=(0, 1))
    blo, bhi = building.min(axis=1), building.max(axis=1)
    selected = building[np.all(bhi >= tlo, axis=1) & np.all(blo <= thi, axis=1)]
    crossings, contact = 0, None
    candidates = tree[np.all(tree.max(axis=1) >= building.min(axis=(0, 1)), axis=1) &
                      np.all(tree.min(axis=1) <= building.max(axis=(0, 1)), axis=1)]
    if len(selected):
        slo, shi = selected.min(axis=1), selected.max(axis=1)
        for tri in candidates:
            near = selected[np.all(shi >= tri.min(axis=0), axis=1) & np.all(slo <= tri.max(axis=0), axis=1)]
            if not len(near):
                continue
            hits = np.zeros(len(near), dtype=bool)
            for i in range(3):
                result, distance = segment_hits(np.broadcast_to(tri[i], (len(near), 3)), np.broadcast_to(tri[(i+1)%3], (len(near), 3)), near)
                if contact is None and result.any():
                    contact = (tri[i]+distance[np.flatnonzero(result)[0]]*(tri[(i+1)%3]-tri[i])).tolist()
                hits |= result
                result, distance = segment_hits(near[:, i], near[:, (i+1)%3], np.broadcast_to(tri, near.shape))
                if contact is None and result.any():
                    first = np.flatnonzero(result)[0]
                    contact = (near[first, i]+distance[first]*(near[first, (i+1)%3]-near[first, i])).tolist()
                hits |= result
            crossings += int(hits.sum())
    if crossings:
        return {"method": "render triangle surface intersection", "crossing_triangle_pairs": crossings, "confidence": "high", "contact_point": contact}
    probes = [tree.mean(axis=(0, 1)), *tree.reshape(-1, 3)[::max(1, tree.size//27)][:8]]
    for point in probes:
        if inside(point, building, (blo, bhi)):
            return {"method": "three-direction render-mesh containment", "crossing_triangle_pairs": 0, "confidence": "medium", "contact_point": point.tolist()}
    return None


def footprint_hit(center, radius, triangles):
    """Circle/triangle XY overlap, with interpolated navmesh height at the closest point."""
    center = np.asarray(center, dtype=float)
    results = []
    for index, triangle in enumerate(triangles):
        a, b, c = triangle
        basis = np.column_stack((b[:2]-a[:2], c[:2]-a[:2]))
        if abs(np.linalg.det(basis)) < 1e-10:
            continue
        uv = np.linalg.solve(basis, center[:2]-a[:2])
        weights = np.array([1-uv.sum(), *uv])
        if np.min(weights) >= 0:
            closest, height = center[:2], float(weights @ triangle[:, 2])
        else:
            choices = []
            for p, q in zip(triangle, np.roll(triangle, -1, axis=0)):
                d = q[:2]-p[:2]
                t = np.clip(np.dot(center[:2]-p[:2], d)/max(np.dot(d, d), 1e-12), 0, 1)
                point = p+t*(q-p)
                choices.append((np.linalg.norm(point[:2]-center[:2]), point))
            _, point = min(choices, key=lambda v: v[0])
            closest, height = point[:2], float(point[2])
        if np.linalg.norm(closest-center[:2]) <= radius and abs(height-center[2]) <= 96:
            results.append((index, height))
    return results


class Geometry:
    def __init__(self, assets, work, reader_dir=None):
        self.assets, self.work = assets, Path(work)
        self.work.mkdir(parents=True, exist_ok=True)
        root = Path(reader_dir) if reader_dir else self.work / "pynifly/io_scene_nifly"
        if not (root / "NiflyDLL.dll").exists():
            data = urllib.request.urlopen(READER_URL).read()
            if hashlib.sha256(data).hexdigest() != READER_SHA256:
                raise ValueError("PyNifly release archive hash differs from the pinned release")
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                archive.extractall(root.parent)
            (root.parent / "download-sha256.txt").write_text(hashlib.sha256(data).hexdigest(), encoding="utf-8")
        if hashlib.sha256((root / "NiflyDLL.dll").read_bytes()).hexdigest() != DLL_SHA256:
            raise ValueError("PyNifly native reader differs from the pinned release")
        sys.path.insert(0, str(root.resolve()))
        from pyn.pynifly import NifFile
        self.reader = NifFile
        self.reader_info = {"name": "PyNifly/NiflyDLL", "version": READER_VERSION, "url": READER_URL,
                            "dll_sha256": hashlib.sha256((root / "NiflyDLL.dll").read_bytes()).hexdigest(),
                            "geometry": "render triangles; no bhk approximation; node transforms accumulated by block identity"}
        self.cache = OrderedDict()
        self.errors = {}
        self.sources = {}

    def load(self, model):
        model = model.replace("/", "\\").lower()
        if not model.startswith("meshes\\"):
            model = "meshes\\" + model
        if model in self.cache:
            self.cache.move_to_end(model)
            return self.cache[model]
        source, data = self.assets.asset(model)
        if data is None:
            self.errors[model] = "Missing winning NIF"
            return None
        digest = hashlib.sha256(data).hexdigest()
        self.sources[model] = {"provider": source, "sha256": digest}
        cache_id = digest + "-" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
        cached = self.work / "meshes" / (cache_id + ".npz")
        if cached.exists():
            with np.load(cached, allow_pickle=False) as z:
                result = {k: z[k] for k in z.files}
        else:
            path = self.work / "meshes" / (digest + ".nif")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            try:
                with self.reader(str(path)) as nif:
                    opaque, canopy, wood, wood_alpha = [], [], [], False
                    scene_tree, scene_canopy, scene_shapes = [], [], []
                    for shape in nif.shapes:
                        vertices = np.asarray(shape.verts, dtype=float)
                        indices = np.asarray(shape.tris, dtype=int)
                        if not len(vertices) or not len(indices):
                            continue
                        node, seen = shape, set()
                        excluded = None
                        while node is not None:
                            if node.id in seen:
                                raise ValueError("Cyclic NIF node parent")
                            seen.add(node.id)
                            name = node.name.casefold()
                            if node.flags & 1:
                                excluded = excluded or "hidden"
                            elif re.search(r"(^|[^a-z])lod(?:\d|[^a-z]|$)", name):
                                excluded = excluded or "LOD"
                            elif node.blockname.startswith("bhk") or "collision" in name:
                                excluded = excluded or "collision"
                            x = node.transform
                            vertices = vertices @ np.asarray(x.rotation).T * x.scale + np.asarray(x.translation)
                            node = node.parent
                        triangles = vertices[indices]
                        (canopy if shape.has_alpha_property else opaque).append(triangles)
                        material = (shape.name+" "+" ".join(str(v) for v in dict(shape.textures).values())).casefold()
                        if "trunk" in material or "bark" in material:
                            wood.append(triangles)
                            wood_alpha |= bool(shape.has_alpha_property)
                        part = "canopy" if shape.has_alpha_property and not ("trunk" in material or "bark" in material) else "tree"
                        scene_shapes.append({"name": shape.name, "block": shape.blockname, "part": part,
                                             "triangles": len(triangles), "excluded": excluded})
                        if excluded is None:
                            (scene_canopy if part == "canopy" else scene_tree).append(triangles)
                    empty = np.empty((0, 3, 3))
                    solid = np.concatenate(opaque) if opaque else empty
                    leaves = np.concatenate(canopy) if canopy else empty
                    all_triangles = np.concatenate((solid, leaves))
                    if not len(all_triangles):
                        raise ValueError("NIF has no render triangles")
                    collision_points = []
                    for owner in nif.nodes.values():
                        collision = owner.collision_object
                        if not collision or not collision.body:
                            continue
                        body = collision.body
                        shape = body.shape
                        while shape and shape.blockname == "bhkMoppBvTreeShape":
                            shape = shape.child
                        points = None
                        if shape and shape.blockname in ("bhkPackedNiTriStripsShape", "bhkCompressedMeshShape", "bhkConvexVerticesShape"):
                            points = np.asarray(shape.vertices, dtype=float)[:, :3]
                        elif shape and shape.blockname == "bhkCapsuleShape":
                            p = shape.properties
                            points = np.array([np.asarray(end)+np.array([math.cos(a), math.sin(a), 0])*radius
                                               for end, radius in ((p.point1, p.radius1), (p.point2, p.radius2))
                                               for a in np.linspace(0, 2*np.pi, 24, endpoint=False)])
                        if points is None or not len(points) or body.blockname == "bhkRigidBodyT":
                            continue
                        points = points*69.99125
                        node = owner
                        while node:
                            x = node.transform
                            points = points @ np.asarray(x.rotation).T*x.scale + np.asarray(x.translation)
                            node = node.parent
                        collision_points.append(points)
                    result = {"opaque": solid, "canopy": leaves, "wood": np.concatenate(wood) if wood else empty,
                              "wood_alpha": np.array(wood_alpha),
                              "bounds": np.array([all_triangles.min(axis=(0, 1)), all_triangles.max(axis=(0, 1))]),
                              "collision_points": np.concatenate(collision_points) if collision_points else np.empty((0, 3))}
                    result.update(scene_tree=np.concatenate(scene_tree) if scene_tree else empty,
                                  scene_canopy=np.concatenate(scene_canopy) if scene_canopy else empty,
                                  scene_shapes=np.asarray(json.dumps(scene_shapes)))
                    np.savez_compressed(cached, **result)
            except Exception as error:
                self.errors[model] = f"{type(error).__name__}: {error}"
                return None
            finally:
                path.unlink(missing_ok=True)
        self.cache[model] = result
        while len(self.cache) > 96:
            self.cache.popitem(last=False)
        return result

    def trunk(self, model):
        mesh = self.load(model)
        if mesh is None:
            return None
        named_wood = len(mesh["wood"]) > 0
        alpha_tested = bool(mesh["wood_alpha"]) if named_wood else not len(mesh["opaque"])
        triangles = mesh["wood"] if named_wood else (mesh["canopy"] if alpha_tested else mesh["opaque"])
        if not len(triangles):
            return None
        vertices = triangles.reshape(-1, 3)
        low = vertices[(vertices[:, 2] >= -64) & (vertices[:, 2] <= 160)]
        if len(low) < 3:
            return None
        center = np.median(low[:, :2], axis=0)
        radius = float(np.quantile(np.linalg.norm(low[:, :2]-center, axis=1), .75))
        radius = max(4., radius)
        collision_low = mesh["collision_points"]
        collision_low = collision_low[(collision_low[:, 2] >= -64) & (collision_low[:, 2] <= 160)]
        radius_source = "render stem"
        if len(collision_low) >= 3:
            center = (collision_low[:, :2].min(axis=0)+collision_low[:, :2].max(axis=0))/2
            radius = max(4., float(np.linalg.norm(collision_low[:, :2]-center, axis=1).max()))
            radius_source = "bhk collision vertices at ground level"
        centroid = triangles.mean(axis=1)
        radial = np.linalg.norm(centroid[:, :2]-center, axis=1)
        selected = triangles if named_wood else triangles[(centroid[:, 2] >= -128) & (radial <= radius*1.5)]
        if not len(selected):
            return None
        z_source = mesh["collision_points"] if len(mesh["collision_points"]) else selected.reshape(-1, 3)
        return {"triangles": selected, "radius": radius, "radius_source": radius_source, "center": center,
                "height": float(selected[:, :, 2].max()), "stem_inferred": not named_wood,
                "z_bounds": [float(z_source[:, 2].min()), float(z_source[:, 2].max())], "alpha_tested": alpha_tested,
                "method": ("named trunk/bark material across its full height (including roots)" if named_wood else
                           "full-height central render stem inferred within 1.5 ground radii")+
                          "; ground band -64..160; bhk footprint when available, otherwise 75th percentile render radius"}
