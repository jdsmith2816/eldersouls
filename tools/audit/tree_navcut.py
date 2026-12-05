"""Stage hash-pinned model NAVCUT prototypes without replacing a winning mesh."""
from __future__ import annotations

from collections import Counter
import hashlib
import math
from pathlib import Path

import numpy as np

GUIDE = "https://www.nexusmods.com/skyrimspecialedition/mods/116552"
CK_WIKI = "https://ck.uesp.net/wiki/NAVCUT"

OBSTACLE_EVIDENCE = {
    "flag": "0x02000000", "name": "Obstacle",
    "xedit": "https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.6/Core/wbDefinitionsTES5.pas",
    "xedit_source_sha256": "53269722c259efeda9e67dd3ed0fba73560b8b954a9230eea0ede07743032f60",
    "xedit_TREE_definition": "15, Has Distant LOD; 25, Obstacle",
    "commonlib": "https://github.com/CharmedBaryon/CommonLibSSE-NG/blob/main/include/RE/T/TESForm.h",
    "commonlib_declaration": "kObstacle = 1 << 25; GetObstacle() tests (flags >> 25) & 1",
    "TREE_inheritance": "TESObjectTREE, TESBoundObject and TESObject do not override GetObstacle",
    "validation_errors_ignored": False, "engine_attach_verified": False,
}

def render_signature(nif):
    result = []
    for shape in nif.shapes:
        digest = hashlib.sha256()
        for values, dtype in ((shape.verts, "<f8"), (shape.tris, "<i4"), (shape.normals, "<f8"), (shape.colors, "<f8")):
            digest.update(np.asarray(values, dtype=dtype).tobytes())
        result.append((shape.name, digest.hexdigest(), bytes(shape.transform), tuple(sorted(dict(shape.textures).items()))))
    return result


def collision_signature(nif):
    result = []
    for node in list(nif.nodes.values()):
        collision = node.collision_object
        if collision and collision.body:
            body = collision.body
            shape = body.shape
            digest = hashlib.sha256()
            child = shape
            while child.blockname == "bhkMoppBvTreeShape":
                code, origin, scale = child.mopp_data
                digest.update(code)
                digest.update(np.asarray([*origin, scale], dtype="<f8").tobytes())
                child = child.child
            if child.blockname in ("bhkPackedNiTriStripsShape", "bhkCompressedMeshShape"):
                digest.update(np.asarray(child.vertices, dtype="<f8").tobytes())
                digest.update(np.asarray(child.triangles, dtype="<i4").tobytes())
            elif child.blockname == "bhkConvexVerticesShape":
                digest.update(np.asarray(child.vertices, dtype="<f8").tobytes())
                digest.update(np.asarray(child.normals, dtype="<f8").tobytes())
            else:
                digest.update(bytes(child.properties))
            properties = body.properties
            physical = [getattr(properties, f) for f in ("collisionFilter_layer", "collisionFilterCopy_layer", "mass", "timeFactor", "gravityFactor", "motionSystem", "solverDeactivation", "qualityType")]
            digest.update(repr(physical).encode())
            digest.update(np.asarray(properties.translation, dtype="<f8").tobytes())
            digest.update(np.asarray(properties.rotation, dtype="<f8").tobytes())
            result.append({"node": node.name, "body": body.blockname, "layer": properties.collisionFilter_layer,
                           "shape": shape.blockname, "geometry_and_body_sha256": digest.hexdigest()})
    return result


def stage_model(geometry, model, destination, expected_sha256, trunk, margin=16):
    """Add one separate hexagonal NAVCUT collision body on one new child NiNode."""
    from pyn.pynifly import BSXFlags, TransformBuf, bhkRigidBodyProps, bhkConvexVerticesShapeProps, PynBufferTypes
    from pyn.nifconstants import HAVOC_SCALE_FACTOR
    provider, data = geometry.assets.asset("meshes\\"+model.replace("/", "\\"))
    if data is None or hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"Winning mesh changed: {model}")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    with geometry.reader(str(destination)) as nif:
        if nif.game not in ("SKYRIM", "SKYRIMSE"):
            raise ValueError("Model NAVCUT prototypes require a Skyrim NIF")
        before = render_signature(nif)
        old_collisions = collision_signature(nif)
        if any(node.name.startswith("ES_NAVCUT_") for node in nif.nodes.values()):
            raise ValueError("Input is already a staged NAVCUT prototype")
        scale = HAVOC_SCALE_FACTOR
        radius = (trunk["radius"]+margin)/(scale*math.cos(math.pi/6))
        center = np.asarray(trunk["center"])/scale
        height = 2048/scale
        points = [[center[0]+radius*math.cos(i*math.pi/3), center[1]+radius*math.sin(i*math.pi/3), z] for z in (-height, height) for i in range(6)]
        apothem = radius*math.cos(math.pi/6)
        normals = [[math.cos((i+.5)*math.pi/3), math.sin((i+.5)*math.pi/3), 0,
                    -apothem-np.dot(center, [math.cos((i+.5)*math.pi/3), math.sin((i+.5)*math.pi/3)])] for i in range(6)]
        normals += [[0, 0, 1, -height], [0, 0, -1, -height]]
        shape_properties = bhkConvexVerticesShapeProps()
        shape_properties.bhkMaterial = 0
        shape_properties.bhkRadius = .005
        shape = nif.add_shape(shape_properties, vertices=points, normals=normals)
        body_properties = bhkRigidBodyProps()
        body_properties.shapeID = shape.id
        body_properties.collisionFilter_layer = 49
        body_properties.collisionFilterCopy_layer = 49
        body_properties.mass = 0
        body_properties.timeFactor = 1
        body_properties.gravityFactor = 1
        body_properties.motionSystem = 5
        body_properties.solverDeactivation = 0
        body_properties.qualityType = 0
        body_properties.rotation[3] = 1
        body = nif.add_block(None, body_properties)
        parent = nif.root.transform
        if parent.scale == 0:
            raise ValueError("Cannot attach a NAVCUT below a zero-scale NIF root")
        xform = TransformBuf()
        inverse = np.asarray(parent.rotation).T
        translation = -(inverse @ np.asarray(parent.translation))/parent.scale
        for i in range(3):
            xform.translation[i] = translation[i]
            for j in range(3):
                xform.rotation[i][j] = inverse[i, j]
        xform.scale = 1/parent.scale
        node = nif.add_node("ES_NAVCUT_Trunk_00", xform, parent=nif.root)
        collision = node.add_collision(body, flags=1, collision_type=PynBufferTypes.bhkCollisionObjectBufType)
        if not shape.id < body.id:
            raise ValueError("NAVCUT body/shape block order is invalid")
        flags = nif.root.get_extra_data(blockname="BSXFlags")
        required = 2 | (8 if old_collisions else 0)
        if flags:
            flags.flags = int(flags.flags) | required
        else:
            BSXFlags.New(nif, flags=required, parent=nif.root)
        nif.save()
    with geometry.reader(str(destination)) as reread:
        after = render_signature(reread)
        if len(before) != len(after):
            raise ValueError("NAVCUT round-trip changed render shape count")
        if before != after:
            raise ValueError("NAVCUT round-trip changed render geometry, normals, colors, transforms or textures")
        new_node = reread.nodes.get("ES_NAVCUT_Trunk_00")
        if new_node is None or new_node.collision_object is None:
            raise ValueError("NAVCUT collision missing after round-trip")
        new_collision = new_node.collision_object
        new_body = new_collision.body
        if new_collision.target.id != new_node.id or new_body.properties.collisionFilter_layer != 49 or new_body.properties.collisionFilterCopy_layer != 49:
            raise ValueError("NAVCUT target/layer failed readback")
        root_x, node_x = reread.root.transform, new_node.transform
        combined_rotation = np.asarray(root_x.rotation) @ np.asarray(node_x.rotation)
        combined_translation = np.asarray(root_x.rotation) @ np.asarray(node_x.translation)*root_x.scale + np.asarray(root_x.translation)
        if not np.allclose(combined_rotation, np.eye(3), atol=1e-5) or not np.allclose(combined_translation, 0, atol=1e-3) or not np.isclose(root_x.scale*node_x.scale, 1):
            raise ValueError("NAVCUT parent transform does not preserve model-space footprint coordinates")
        new_shape = new_body.shape
        if new_shape.blockname != "bhkConvexVerticesShape" or len(new_shape.vertices) != 12:
            raise ValueError("NAVCUT prism failed readback")
        if not new_shape.id < new_body.id < new_collision.id:
            raise ValueError("NAVCUT collision block order failed readback")
        current = collision_signature(reread)
        remaining = [r for r in current if r["node"] != "ES_NAVCUT_Trunk_00"]
        fields = ("node", "body", "layer", "shape", "geometry_and_body_sha256")
        if sorted(tuple(r[f] for f in fields) for r in old_collisions) != sorted(tuple(r[f] for f in fields) for r in remaining):
            raise ValueError("NAVCUT round-trip changed original collision bodies")
        result = {"model": model, "provider": provider, "input_sha256": expected_sha256,
                  "output_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(), "output": str(destination),
                  "game": reread.game, "render_shapes": len(after), "render_geometry_unchanged": True,
                  "original_collision_bodies_preserved": len(old_collisions), "navcut_layer": 49,
                  "shape": "hexagonal prism", "vertices": 12, "radius_units": trunk["radius"]+margin,
                  "prism_circumradius_units": (trunk["radius"]+margin)/math.cos(math.pi/6),
                  "vertical_extent_units": [-2048, 2048], "collision_target_valid": True,
                  "block_order": [new_shape.id, new_body.id, new_collision.id],
                  "base_record_flag_required": "0x02000000", "obstacle_flag_evidence": OBSTACLE_EVIDENCE, "runtime_verified": False}
    return result


def model_coverage(state, geometry):
    df_bases = Counter(state["refs"][k]["base"] for k in state["df_refs"] if k in state["refs"] and not state["refs"][k]["flags"] & (0x20 | 0x800))
    all_bases = Counter(r["base"] for r in state["refs"].values() if not r["flags"] & (0x20 | 0x800))
    exterior_bases = Counter(r["base"] for r in state["refs"].values() if r["world"] and not r["flags"] & (0x20 | 0x800))
    rows = []
    for identity, count in df_bases.most_common():
        base = state["bases"].get(identity, {})
        model = base.get("model")
        if base.get("kind") != "TREE" or not model:
            continue
        provider, data = geometry.assets.asset("meshes\\"+model)
        rows.append({"base": identity, "edid": base.get("edid"), "base_winner": base.get("plugin"),
                     "dark_forests_instances": count, "winning_instances": all_bases[identity], "winning_exterior_instances": exterior_bases[identity], "model": model,
                     "mesh_provider": provider, "sha256": hashlib.sha256(data).hexdigest() if data else None})
    return rows


def performance_rows(state, coverage, geometry):
    from tree_geometry import transform

    owned = set(state["df_refs"])
    trees = [r for k, r in state["refs"].items() if k in owned and r["world"] and
             not r["flags"] & (0x20 | 0x800) and state["bases"].get(r["base"], {}).get("kind") == "TREE"]
    dense = Counter((r["world"], *(math.floor(v/4096) for v in r["position"][:2])) for r in trees)
    meshes = {}
    for mesh in state["nav"].values():
        valid = [i for i, t in enumerate(mesh["triangles"]) if not t[6] & (8 | 0x200)]
        if valid:
            identity = (mesh["world"], *mesh["grid"])
            if identity not in meshes or len(valid) > len(meshes[identity][1]):
                meshes[identity] = (mesh, valid)
    cell, count = next(((c, n) for c, n in dense.most_common() if c in meshes), (None, 0))
    if cell is None:
        raise ValueError("No Dark Forests TREE cell has a winning walkable NAVM for a benchmark route")
    mesh, valid = meshes[cell]
    valid_set = set(valid)
    vertices, triangles = np.asarray(mesh["vertices"], dtype=float), np.asarray(mesh["triangles"], dtype=int)
    centers = vertices[triangles[:, :3]].mean(axis=1)
    adjacency = {i: [int(n) for side, n in enumerate(triangles[i, 3:6])
                     if not triangles[i, 6] & (1 << side) and n in valid_set] for i in valid}

    def traverse(start):
        queue, parents = [start], {start: None}
        for current in queue:
            for neighbor in adjacency[current]:
                if neighbor not in parents:
                    parents[neighbor] = current
                    queue.append(neighbor)
        return queue, parents

    remaining, components = set(valid), []
    while remaining:
        component, _ = traverse(min(remaining))
        components.append(component)
        remaining.difference_update(component)
    component = max(components, key=len)
    local = sorted((r for r in trees if (r["world"], *(math.floor(v/4096) for v in r["position"][:2])) == cell), key=lambda r: r["key"])
    common = Counter(r["base"] for r in local).most_common(1)[0][0]
    profiles, footprints, unavailable = {}, [], []
    for ref in local:
        base = ref["base"]
        if base not in profiles:
            profiles[base] = geometry.trunk(state["bases"][base]["model"])
        profile = profiles[base]
        if profile is None:
            unavailable.append(ref["key"])
            continue
        center = transform([*profile["center"], 0], ref)
        closest = min(valid, key=lambda i: float(np.sum((centers[i, :2]-center[:2])**2)))
        center[2] = centers[closest, 2]
        footprints.append({"tree": ref["key"], "position": center.tolist(), "radius_units": profile["radius"]*ref["scale"]+16,
                           "height_units": 4096, "rotation": ref["rotation"], "synthetic_stress_box": False})
    clear = [i for i in component if all(np.linalg.norm(centers[i, :2]-np.asarray(f["position"][:2])) >= f["radius_units"]+96 for f in footprints)]
    endpoints = set(clear if len(clear) >= 2 else component)
    queue, _ = traverse(min(endpoints))
    start = next(i for i in reversed(queue) if i in endpoints)
    queue, parents = traverse(start)
    finish = next(i for i in reversed(queue) if i in endpoints)
    route, current = [], finish
    while current is not None:
        route.append(current)
        current = parents[current]
    route.reverse()
    layout = footprints[:200]
    while len(layout) < 200:
        index = valid[(len(layout)-len(footprints)) % len(valid)]
        layout.append({"tree": None, "position": centers[index].tolist(), "radius_units": 32, "height_units": 4096,
                       "rotation": [0, 0, 0], "synthetic_stress_box": True, "navmesh_triangle": index})
    scenarios = [("baseline-N0", "No NAVCUT prototype", 0), ("A-N50", "50 per-reference boxes", 50),
                 ("A-N200", "200 per-reference boxes, including explicitly identified stress-only boxes", 200),
                 ("B-common", f"Embedded NAVCUT only on locally common base {common}", None),
                 ("B-all", "Embedded NAVCUT on every audited TREE base; no per-reference boxes", None)]
    return {"schema": "elder-souls.tree-navcut-comparison.v2", "worldspace": cell[0], "cell": list(cell[1:]), "dark_forests_count": count,
            "global_densest_cell": {"worldspace": dense.most_common(1)[0][0][0], "cell": list(dense.most_common(1)[0][0][1:]),
                                    "count": dense.most_common(1)[0][1]},
            "common_base": common, "common_base_cell_instances": sum(r["base"] == common for r in local),
            "common_base_global_instances": next((r["winning_instances"] for r in coverage if r["base"] == common), None),
            "route": {"navmesh": mesh["key"], "provider": mesh["plugin"], "triangles": route,
                      "centroid_waypoints": centers[route].tolist(), "spawn_position": (centers[start]+[0, 0, 8]).tolist(),
                      "goal_position": centers[finish].tolist(), "endpoints_clear_of_resolved_trunks": len(clear) >= 2,
                      "actor_base": "017146:skyrim.esm", "actor_editor_id": "EncSoldierImperialBretonM02MaleYoungEager",
                      "goal_marker_base": "00003B:skyrim.esm", "api": "Actor.PathToReference(goal, 0.0)", "timeout_seconds": 120,
                      "instructions": "Use an isolated temporary actor with combat/packages suppressed, not an existing NPC. Record failures and timeouts; never discard a stuck baseline.",
                      "api_source": "https://ck.uesp.net/wiki/PathToReference_-_Actor"},
            "box_layout_first_N": layout, "unavailable_trunk_geometry": unavailable,
            "layout_scope": "Performance fixtures only, not approved release placements. Synthetic boxes are at actual walkable triangle centroids; overlapping cuts are possible. Record actual unique active cuts.",
            "rows": [{"id": name, "configuration": config, "box_count": n, "repetitions": 5,
                      "order": "Alternate baseline and each option; reload the same pre-attach save",
                      "metrics": ["load request until target cell and ready player 3D, milliseconds; include subsequent attach work in the frame trace",
                                  "median and p95 frame time for 30 seconds with a fixed camera at the route start",
                                  "NPC route time, completion, bump/stuck count and timeouts"],
                      "controls": "Same game build, profile, pre-attach save, actor, route, camera, weather, speed and tree visibility. Record actual loaded cutter count and active cuts.",
                      "status": "pending game batch; no offline performance inference"} for name, config, n in scenarios],
            "recommendation": "Use option A for reviewed problem references until measured cell-attach/pathing results justify option B. Option B affects every loaded instance of a patched base. Neither fixes building clipping.",
            "sources": [CK_WIKI, GUIDE]}
