"""Audit height gaps, rebuild the pinned repair and check its staged overlay."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import copy
import gzip
import importlib.util
import json
from pathlib import Path
import struct
import subprocess

import numpy as np

import landscape_seams as seams
from landscape_records import HeightSnapshot, accessibility, records
from landscape_fix_report import write_report

def distribution(rows):
    values = [row["max_height_difference"] for row in rows]
    return {"under 2": sum(0 < n < 2 for n in values), "2 to under 8": sum(2 <= n < 8 for n in values),
            "8 to under 32": sum(8 <= n < 32 for n in values), "32 through 128": sum(32 <= n <= 128 for n in values),
            "over 128": sum(n > 128 for n in values)}


def heights(snapshot):
    findings = seams.audit(snapshot)
    coordinates = snapshot.coordinates()
    for row in findings.values():
        if row["kind"] == "height":
            row["accessibility"] = accessibility(row, snapshot, coordinates)
    return findings


def decode_validation(paths, snapshot, out):
    """Check raw bytes, Mutagen's array mapping and an independent prefix-sum decoder."""
    exported, _ = seams.export(paths, "vanilla-classic", out, True)
    wanted = {"00003C:Skyrim.esm": {(0, 0), (1, 0), (-26, -9), (-25, -9)},
              "000800:Dragonborn.esm": {(7, 10), (8, 10)}}
    selected = {}
    with gzip.open(exported, "rt", encoding="utf-8-sig") as stream:
        for line in stream:
            row = json.loads(line)
            if row["kind"] == "cell" and not row.get("topCell") and (row.get("x"), row.get("y")) in wanted.get(row["world"], set()) and row.get("land"):
                selected[row["key"]] = row
    result = []
    coordinates = snapshot.coordinates()
    for row in selected.values():
        land = row["land"]
        deltas = np.frombuffer(base64.b64decode(land["gradients"]), dtype=np.int8).reshape(33, 33).astype(np.float64)
        anchors = np.cumsum(deltas[:, 0]) + land["offset"]
        deltas[:, 0] = 0
        reference = (np.cumsum(deltas, axis=1) + anchors[:, None]) * 8
        actual = snapshot.full[land["key"]]
        if not np.array_equal(reference.ravel(), actual):
            raise AssertionError(f"Raw VHGT differs from independent Mutagen decode: {row['key']}")
        cell = coordinates[row["world"], row["x"], row["y"]]
        for direction, points in seams.DIRECTIONS.items():
            assert tuple(reference[y, x] for x, y in points) == cell.geometry["height:" + direction]
        result.append({"cell": row["key"], "land": land["key"], "grid": [row["x"], row["y"]],
            "offset": land["offset"], "first_deltas": list(base64.b64decode(land["gradients"])[:4]),
            "heights_SW_SE_NW_NE": [reference[0, 0], reference[0, 32], reference[32, 0], reference[32, 32]],
            "all_1089_values_match": True})
    assert len(result) == 6, f"Expected three vanilla pairs, got {len(result)} cells"
    pairs = []
    for world, x, y in (("00003C:Skyrim.esm", 0, 0), ("00003C:Skyrim.esm", -26, -9), ("000800:Dragonborn.esm", 7, 10)):
        a, b = coordinates[world, x, y], coordinates[world, x+1, y]
        pairs.append({"world": world, "a": [x, y], "b": [x+1, y], "comparison": "A column 32 against B column 0, south to north",
            "a_east": list(a.geometry["height:E"]), "b_west": list(b.geometry["height:W"]),
            "max_gap": max(abs(u-v) for u,v in zip(a.geometry["height:E"], b.geometry["height:W"]))})
    return {"cells": result, "pairs": pairs, "method": "Raw plugin bytes are decoded by the audit; Mutagen independently exports its [x,y] array. A NumPy signed-int8 prefix sum down column zero and across each row reconstructs all heights, then multiplies by eight. Signed XCLC coordinates identify pairs, including negative coordinates."}


def curator_check(snapshot):
    coordinates = snapshot.coordinates()
    rows = []
    for (key, direction), evidence in snapshot.curator_edges.items():
        cell = snapshot.cells[key]
        x, y = cell.record["x"], cell.record["y"]
        dx, dy, opposite = {"E": (1, 0, "W"), "W": (-1, 0, "E"), "N": (0, 1, "S"), "S": (0, -1, "N")}[direction]
        other = coordinates.get((cell.record["world"], x+dx, y+dy))
        if other and other.geometry.get("height:" + opposite):
            gap = max(abs(a-b) for a,b in zip(cell.geometry["height:" + direction], other.geometry["height:" + opposite]))
            rows.append({"cell": key, "edge": direction, "plugin": evidence["plugin"], "gap": gap})
    forwarded = [cell for cell in snapshot.cells.values() if any(h["plugin"] in ("Elder Souls - General Patch.esp", "Synthesis.esp") for h in cell.history)]
    return {"height_authored_edges": rows, "land_cells_in_list_patch_history": len(forwarded),
        "limits": "An identical LAND forward is not evidence of a curator seam repair. Only a height-changing list-owned override identifies an authored edge. A known curator location is required if this set is empty."}


def overlay_check(before, after, intended):
    introduced = sorted(after.keys() - before.keys())
    removed = sorted(before.keys() - after.keys())
    worsened = []
    for key in before.keys() & after.keys():
        for metric in ("max_height_difference", "max_angle_degrees", "max_channel_difference"):
            if metric in before[key] and metric in after[key] and after[key][metric] > before[key][metric] + 1e-6:
                worsened.append({"id": key, "metric": metric, "before": before[key][metric], "after": after[key][metric]})
    unresolved = sorted(set(intended) & after.keys())
    return {"introduced": introduced, "removed": removed, "worsened": worsened, "unresolved_intended": unresolved,
            "before_counts": dict(Counter(r["kind"] for r in before.values())),
            "after_counts": dict(Counter(r["kind"] for r in after.values())),
            "passed": not (introduced or worsened or unresolved)}


def plugin_budget(path):
    own, total, counts = 0, 0, Counter()
    masters = []
    esl = False
    for record, _, _ in records(path, {b"TES4", b"WRLD", b"CELL", b"LAND", b"REFR", b"NAVM"}):
        if record.type == "TES4":
            masters = [d for tag,d in record.subs if tag == b"MAST"]
            esl = bool(record.flags & 0x200)
        else:
            total += 1
            counts[record.type] += 1
            own += record.fid >> 24 == len(masters)
    assert esl and own == 0, "The repair must be an override-only ESL"
    assert not counts["REFR"] and not counts["NAVM"]
    return {"esl": esl, "new_records": own, "override_records": total, "by_type": dict(counts),
            "limit": "The light-plugin object-ID limit applies to NEW records, not overrides. This plugin adds zero object IDs."}


def preservation_check(paths, plugin):
    def load(selected_paths, wanted=None):
        selected = {}
        names = {p.name.casefold():p.name for p in paths}
        for path in selected_paths:
            masters = []
            for record, _, _ in records(path, {b"TES4", b"LAND"}):
                if record.type == "TES4":
                    masters = [d.rstrip(b"\0").decode("cp1252") for tag,d in record.subs if tag == b"MAST"] + [path.name]
                    continue
                def key(fid):
                    name = masters[fid >> 24]
                    return f"{fid & 0xFFFFFF:06X}:{names.get(name.casefold(),name)}" if fid else "Null"
                identity = key(record.fid)
                if wanted is not None and identity not in wanted:
                    continue
                height = record.get(b"VHGT")
                values = seams.decode_vhgt(struct.unpack_from("<f",height)[0],height[4:1093])
                other = []
                for tag,data in record.subs:
                    if tag in (b"VHGT",b"VNML"):
                        continue
                    other.append((tag,(key(struct.unpack_from("<I",data)[0]),data[4:]) if tag in (b"BTXT",b"ATXT") else data))
                selected[identity] = (values,other)
        return selected
    patched = load([plugin])
    original = load(paths,set(patched))
    changed = []
    for key,(after,parts) in patched.items():
        before,previous_parts = original[key]
        if parts != previous_parts:
            raise AssertionError(f"Texture, color or other LAND subrecords changed in {key}")
        moved = [i for i,(a,b) in enumerate(zip(before,after)) if a != b]
        if any(i % 33 not in (0,32) and i // 33 not in (0,32) for i in moved):
            raise AssertionError(f"An interior vertex moved in {key}")
        changed.append({"land":key,"moved_boundary_vertices":len(moved),"interior_vertices_unchanged":961})
    return {"lands":changed,"texture_color_and_other_land_subrecords_unchanged":True,
            "texture_findings_invariant":"All layer links, layer headers and VTXT payloads remain identical after master-index normalization."}


def screenshot_plan(rows, after_edges=None):
    targets = []
    for row in rows:
        samples = [entry["sample"] for entry in row["accessibility"]["samples"] if entry["state"] == "reachable candidate"]
        if after_edges is not None:
            after_a, after_b = after_edges[row["id"]]
            samples = [sample for sample in samples if row["heights_a"][sample] != after_a[sample]
                       or row["heights_b"][sample] != after_b[sample]]
        if not samples:
            raise ValueError(f"No changed reachable screenshot sample for {row['id']}")
        sample = max(samples,key=lambda sample:(abs(row["heights_a"][sample]-row["heights_b"][sample]),-sample))
        gap = abs(row["heights_a"][sample]-row["heights_b"][sample])
        targets.append((row,sample,gap))
    views = []
    for i,(row,sample,gap) in enumerate(sorted(targets,key=lambda target:(-target[2],target[0]["id"]))[:10],1):
        x, y = seams.DIRECTIONS[row["edge"]][sample]
        position = [row["a"]["cell"][0]*4096+x*128,row["a"]["cell"][1]*4096+y*128,
                    max(row["heights_a"][sample],row["heights_b"][sample])]
        camera = {"position":[position[0],position[1]-384,position[2]+192],"pitch_degrees":18,"yaw_degrees":0}
        note = "Use the same absolute camera position in both phases. Exposure is not screenshot-verified."
        if row["id"] == "000800:Dragonborn.esm|7,10|E|height":
            camera = {"position":[33418,42346,3178],"pitch_degrees":22,"yaw_degrees":270}
            note = "The archived before capture from this east-side pose exposes the tear. The old south-side pose is blocked by a boulder."
        views.append({"name":f"height-gap-{i:02}","finding":row["id"],"cow":row["command"],"world":row["world"],
                      "position":position,"camera":camera,"sample":sample,"gap_units":gap,
                      "whole_edge_max_gap_units":row["max_height_difference"],"note":note})
    return {"schema":2,"views":views}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", type=Path, default=seams.ROOT / "MO2")
    parser.add_argument("--original", type=Path, default=seams.ROOT / "lanes/original")
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--out", type=Path, default=seams.ROOT / ".scratch/landscape-gaps")
    parser.add_argument("--stage", type=Path, default=seams.ROOT / ".scratch/landscape", help="Stable terrain build folder, separate from report output")
    parser.add_argument("--audit-only", action="store_true", help="Validate counts without building or overlaying a repair")
    parser.add_argument("--repair-plan", type=Path, help="Check a proposed hash-pinned plan instead of the reviewed default")
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to((seams.ROOT / ".scratch").resolve()):
        parser.error("All outputs must remain under .scratch")
    out.mkdir(parents=True, exist_ok=True)
    active = seams.release(args.instance.resolve(), args.profile)
    own_overlay = [p for p in active if p.name.casefold() == "elder souls - landscape fixes.esp"]
    paths = [p for p in active if p not in own_overlay]
    masters = [p for p in paths if p.name in seams.BASE_MASTERS]
    subprocess.run(["dotnet", "build", str(seams.PROJECT), "--nologo", "-v", "quiet"], check=True)
    vanilla = HeightSnapshot().load_plugins(masters)
    baseline = heights(vanilla)
    validation = decode_validation(masters, vanilla, out)
    (out / "decode-validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    current = vanilla.load_plugins([p for p in paths if p.name not in seams.BASE_MASTERS])
    before = heights(current)
    original = HeightSnapshot().load_plugins(seams.release(args.original.resolve(), args.profile))
    old = heights(original)
    seams.classify(before, old, baseline, {})
    curator = curator_check(current)
    base_heights = [r for r in baseline.values() if r["kind"] == "height"]
    height_rows = [r for r in before.values() if r["kind"] == "height"]
    for row in height_rows:
        base = baseline.get(row["id"])
        row["vanilla"] = "absent" if not base else "unchanged" if row["boundary_signature"] == base["boundary_signature"] else "modified"
        row["vanilla_gap"] = base.get("max_height_difference", 0) if base else 0
    counts = {"vanilla": len(base_heights), "classic": len(height_rows),
        "vanilla_distribution": distribution(base_heights), "classic_distribution": distribution(height_rows),
        "vanilla_by_world": dict(Counter(r["world"] for r in base_heights)),
        "vanilla_sizes_by_world": {world: distribution([r for r in base_heights if r["world"] == world]) for world in {r["world"] for r in base_heights}},
        "original": sum(r["kind"] == "height" for r in old.values()),
        "unique_terrain_edges": {"classic":len({seams.terrain_identity(r) for r in height_rows}),
            "vanilla":len({seams.terrain_identity(r) for r in base_heights}),
            "original":len({seams.terrain_identity(r) for r in old.values() if r["kind"] == "height"})},
        "height_relative_to_1_5_3": dict(Counter(r["relative_to_1_5_3"] for r in height_rows)),
        "reachability": {state: distribution([r for r in height_rows if r["accessibility"]["status"] == state]) for state in ("reachable candidate", "unreachable")}}
    result = {"schema": 1, "inputs": current.plugins.copy(), "original_inputs": original.plugins,
              "excluded_active_overlay": [{"path":seams.relative(p),"sha256":seams.digest(p)} for p in own_overlay],
              "counts": counts, "curator": curator, "height_edges": height_rows}
    del original, old
    control_dir = seams.ROOT / ".scratch/flat-rows/landscape/angles-before"
    control_image,control_log = control_dir / "east.png",control_dir / "runtime.jsonl"
    if control_image.is_file() and control_log.is_file():
        events = [json.loads(line) for line in control_log.read_text(encoding="utf-8").splitlines()]
        by_label = {event["label"]:event for event in events}
        mods = by_label["loaded-mods"]["response"]
        names = {row["name"].casefold() for branch in ("plugins","lightPlugins") for row in mods[branch]}
        pose = by_label["east-pose"]["response"]
        if "elder souls - landscape fixes.esp" not in names and all(abs(pose[key]-value)<1 for key,value in (("camX",33418),("camY",42346),("camZ",3178))):
            result["existing_visibility_control"] = {"image":seams.relative(control_image),"sha256":seams.digest(control_image),
                "runtime_log":seams.relative(control_log),"plugin_absent":True,
                "pose":{key:pose[key] for key in ("camX","camY","camZ","camPitch","camYaw")},
                "capture_flags":by_label["east"]["response"].get("degraded",[]),"scope":"Archived before frame only. Not a ten-view comparison."}
    candidates = [r for r in height_rows if r["accessibility"]["status"] == "reachable candidate" and r["vanilla"] != "unchanged"]
    (out / "screenshot-candidates.json").write_text(json.dumps(screenshot_plan(candidates), indent=2), encoding="utf-8")
    (out / "audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_report(out,result)
    plan = None
    if not args.audit_only:
        spec = importlib.util.spec_from_file_location("landscape_builder", seams.ROOT / "tools/fix/landscape.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        plan_path = args.repair_plan or builder.PLAN
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        reviewed_paths = {Path(entry["path"]).name.casefold():(seams.ROOT / entry["path"]).resolve() for entry in plan["inputs"]}
        active_paths = {path.name.casefold():path.resolve() for path in paths}
        if any(active_paths.get(name) != path for name,path in reviewed_paths.items()):
            raise ValueError("A reviewed terrain provider is inactive or has moved. Refresh the audit and rebase the plan.")
        if [path.name.casefold() for path in paths if path.name.casefold() in reviewed_paths] != list(reviewed_paths):
            raise ValueError("The reviewed terrain load order changed. Refresh the audit and rebase the plan.")
        footprint = set(plan.get("normalCells", [])) | {key for op in plan["operations"] for key in (op["sourceCell"],op["targetCell"])}
        providers = {current.worlds[op["world"]]["plugin"].casefold() for op in plan["operations"]}
        for key in footprint:
            cell = current.cells.get(key)
            if cell is None:
                raise ValueError(f"A reviewed terrain CELL is absent: {key}")
            providers.add(cell.record["plugin"].casefold())
            if cell.land:
                providers.add(cell.land["plugin"].casefold())
        if providers - reviewed_paths.keys():
            raise ValueError(f"New winning terrain metadata needs a plan rebase: {sorted(providers-reviewed_paths.keys())}")
        plugin = builder.build(args.stage,plan_path)
        result["preservation"] = preservation_check(paths,plugin)
        active_before = None
        if own_overlay:
            active_snapshot = copy.deepcopy(current)
            first_overlay = min(active.index(path) for path in own_overlay)
            active_snapshot.load_plugins(active[first_overlay:])
            active_before = heights(active_snapshot)
            del active_snapshot
        current.load_plugins([plugin])
        after = heights(current)
        result["overlay"] = overlay_check(before, after, plan.get("findings", []))
        if active_before is not None:
            result["active_overlay_regression"] = overlay_check(active_before,after,[])
            result["overlay"]["passed"] = result["overlay"]["passed"] and result["active_overlay_regression"]["passed"]
            del active_before
        coordinates = current.coordinates()
        a = coordinates["000800:Dragonborn.esm",7,10].geometry["height:E"]
        b = coordinates["000800:Dragonborn.esm",8,10].geometry["height:W"]
        normal_gap = seams.compare_vectors(coordinates["000800:Dragonborn.esm",7,10].geometry["normals:E"],
                                          coordinates["000800:Dragonborn.esm",8,10].geometry["normals:W"],True)
        corner_normals = [coordinates["000800:Dragonborn.esm",7,10].geometry["normals:E"][:3],
                          coordinates["000800:Dragonborn.esm",8,10].geometry["normals:W"][:3],
                          coordinates["000800:Dragonborn.esm",7,9].geometry["normals:N"][-3:],
                          coordinates["000800:Dragonborn.esm",8,9].geometry["normals:N"][:3]]
        result["positive_control"] = {"edge":"Bonemist Crypt 7,10 E",
            "before_gap":before.get("000800:Dragonborn.esm|7,10|E|height",{}).get("max_height_difference",0),
            "after_gap":max(abs(x-y) for x,y in zip(a,b)),"after_normal_angle_degrees":normal_gap[0] if normal_gap else 0,
            "south_corner_normal_copies_match":len(set(corner_normals)) == 1}
        if result["positive_control"]["after_gap"] != 0 or normal_gap or len(set(corner_normals)) != 1:
            result["overlay"]["passed"] = False
        result["plugin"] = {"path": seams.relative(plugin), "sha256": seams.digest(plugin), **plugin_budget(plugin)}
        selected = [row for row in candidates if row["id"] in plan.get("findings", [])]
        if result["overlay"]["passed"]:
            after_edges = {}
            for row in selected:
                opposite = {"E":"W","N":"S"}[row["edge"]]
                after_a = coordinates[(row["world_key"],*row["a"]["cell"])].geometry[f"height:{row['edge']}"]
                after_b = coordinates[(row["world_key"],*row["b"]["cell"])].geometry[f"height:{opposite}"]
                after_edges[row["id"]] = (after_a,after_b)
            camera_plan = {**screenshot_plan(selected,after_edges),"plugin_path":seams.relative(plugin),"plugin_sha256":seams.digest(plugin)}
            pending_cameras = out / ".screenshots.json.tmp"
            pending_cameras.write_text(json.dumps(camera_plan,indent=2),encoding="utf-8")
            pending_cameras.replace(out / "screenshots.json")
    (out / "audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_report(out,result,plan)
    print(json.dumps({"counts": counts, "curator": curator, "overlay": result.get("overlay"),
                      "active_overlay_regression":result.get("active_overlay_regression"),"plugin": result.get("plugin")}, indent=2))
    if result.get("overlay", {}).get("passed") is False:
        raise SystemExit("Overlay check failed; see audit.json")


if __name__ == "__main__":
    main()
