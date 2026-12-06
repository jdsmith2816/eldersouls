"""Synthetic behavior checks. Run python -m pytest tools/audit/test_tree_clipping.py."""
import math
import struct

import numpy as np
import pytest

from tree_clipping import coordinates, navmesh, review_cases, screenshots, terrain_at, terrain_findings
from tree_geometry import footprint_hit, mesh_intersection, obb, obb_overlap, rotation


def box(lo, hi):
    vertices = np.array([[x, y, z] for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])], dtype=float)
    faces = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
    return vertices[np.asarray(faces)]


def test_tree_inside_box_building_is_geometry_confirmed():
    tree = box([-5, -5, -5], [5, 5, 80])
    building = box([-50, -50, -10], [50, 50, 100])
    evidence = mesh_intersection(tree, building)
    assert evidence is not None
    assert evidence["method"] == "three-direction render-mesh containment"
    assert mesh_intersection(tree+200, building) is None


def test_tree_crosses_wall_and_canopy_alone_is_separate():
    tree = box([-5, -5, 0], [5, 5, 80])
    wall = box([0, -50, -10], [50, 50, 100])
    assert mesh_intersection(tree, wall)["crossing_triangle_pairs"] > 0
    roof = box([-100, -100, 200], [100, 100, 220])
    assert mesh_intersection(tree, roof) is None
    assert mesh_intersection(box([-60, -60, 190], [60, 60, 210]), roof) is not None


def terrain_state(height=0):
    cell = {"key": "000001:fixture.esm", "world": "000002:fixture.esm", "grid": [0, 0], "deleted": False, "name": "Fixture"}
    ref = {"key": "000003:Dark_Forests_FULL.esp", "base": "000004:fixture.esm", "plugin": "Dark_Forests_FULL.esp", "world": cell["world"], "cell": cell["key"],
           "position": [2048., 2048., 200.], "rotation": [0, 0, 0], "scale": 1., "flags": 0}
    return {"cells": {cell["key"]: cell}, "worlds": {cell["world"]: {"edid": "FixtureWorld"}}, "locations": {},
            "lands": {cell["key"]: {"key": "000005:fixture.esm", "plugin": "ChangedTerrain.esp", "height_author": "ChangedTerrain.esp", "heights": [height]*1089, "initial": [200.]*1089}},
            "refs": {ref["key"]: ref}, "bases": {ref["base"]: {"kind": "TREE"}}, "df_refs": [ref["key"]]}


def test_floating_200_above_changed_land_is_attributed():
    state = terrain_state()
    profiles = {"000004:fixture.esm": {"root_offset": 0, "mad": 0, "samples": 20}}
    rows, coverage = terrain_findings(state, coordinates(state), profiles, 48)
    assert coverage["compared"] == 1
    assert len(rows) == 1
    assert rows[0]["kind"] == "floating"
    assert rows[0]["delta_units"] == 200
    assert rows[0]["land_height_last_changed_by"] == "ChangedTerrain.esp"
    assert rows[0]["terrain_change_units"] == -200
    assert rows[0]["confidence"] == "high"
    assert rows[0]["disable_candidate"] is True


def test_scaled_root_offset_and_buried_case():
    state = terrain_state(250)
    ref = next(iter(state["refs"].values()))
    ref["scale"] = 2
    profiles = {ref["base"]: {"root_offset": 50, "mad": 0, "samples": 20}}
    rows, _ = terrain_findings(state, coordinates(state), profiles, 48)
    assert rows[0]["delta_units"] == 50
    ref["position"][2] = 0
    rows, _ = terrain_findings(state, coordinates(state), profiles, 48)
    assert rows[0]["kind"] == "buried"
    assert rows[0]["delta_units"] == -150


def test_bilinear_grid_and_negative_cell_coordinates():
    state = terrain_state()
    cell = next(iter(state["cells"].values()))
    cell["grid"] = [-1, -1]
    land = next(iter(state["lands"].values()))
    land["heights"] = [x*8+y*16 for y in range(33) for x in range(33)]
    value = terrain_at(state, coordinates(state), cell["world"], [-4096+64, -4096+64, 0])
    assert value[0] == 12


def test_rotated_obb_rejects_aabb_false_positive():
    ref = {"position": [0, 0, 0], "rotation": [0, 0, math.pi/4], "scale": 1}
    a = obb(ref, [-100, -2, -2, 100, 2, 2])
    b = obb({**ref, "position": [60, 60, 0]}, [-100, -2, -2, 100, 2, 2])
    assert not obb_overlap(a, b)
    assert np.allclose(rotation([0, 0, math.pi/2]) @ [1, 0, 0], [0, -1, 0])
    assert np.allclose(rotation([math.pi/2, 0, math.pi/2]) @ [1, 0, 0], [0, 0, 1])


def test_navmesh_decodes_flags_and_footprint_not_just_center():
    data = struct.pack("<IIIII", 12, 0, 1, 0, 3)
    data += struct.pack("<9f", 0, 0, 0, 100, 0, 0, 0, 100, 0)
    data += struct.pack("<I8H", 1, 0, 1, 2, 0xFFFF, 0xFFFF, 0xFFFF, 0x441, 0)
    data += struct.pack("<II", 0, 0)
    result = navmesh(data)
    assert result["triangles"][0][6] == 0x441
    tri = np.asarray(result["vertices"])[[0, 1, 2]][None, :, :]
    assert footprint_hit([-5, 5, 0], 10, tri) == [(0, 0.)]
    assert footprint_hit([-20, 5, 0], 10, tri) == []
    assert footprint_hit([5, 5, 200], 10, tri) == []


def test_surface_contact_point_is_on_the_intersected_wall():
    evidence = mesh_intersection(box([-5, -5, 0], [5, 5, 80]), box([0, -50, -10], [50, 50, 100]))
    point = evidence["contact_point"]
    assert np.isclose(point[0], 0)
    assert -5 <= point[1] <= 5
    assert 0 <= point[2] <= 80


def test_review_cameras_use_distinct_trees_and_real_contact_points():
    common = {"kind": "trunk clipping", "confidence": "high", "dark_forests": True, "object_model": "architecture/house.nif",
              "worldspace": "000001:fixture.esm", "cell": [0, 0], "tree_position": [0, 0, 0], "contact_point": [100, 200, 300]}
    rows = [{**common, "tree": "000002:fixture.esm", "object": "000004:fixture.esm", "score": 100, "id": "first"},
            {**common, "tree": "000002:fixture.esm", "object": "000005:fixture.esm", "score": 90, "id": "duplicate"},
            {**common, "tree": "000003:fixture.esm", "object": "000006:fixture.esm", "score": 80, "id": "second"}]
    assert [r["id"] for r in review_cases(rows, 10)] == ["first", "second"]
    cameras = screenshots(rows)["rows"]
    assert len(cameras) == 2
    assert cameras[0]["target"] == [100, 200, 396]


def test_review_groups_keep_roads_wayshrines_and_buildings_separate():
    from tree_review import clip_group, page_model, render_page
    road = {"kind": "trunk clipping", "object_edid": "RoadStraight01", "object_model": "landscape/roads/roadstraight01.nif",
            "object": "000010:fixture.esp", "object_provider": "Roads.esp", "tree": "0000AA:Dark_Forests_FULL.esp",
            "tree_provider": "Dark_Forests_FULL.esp", "confidence": "high", "dark_forests": True, "score": 50, "id": "road",
            "crossing_triangle_pairs": 12, "worldspace_name": "Tamriel", "cell": [1, 2], "location": "Whiterun"}
    shrine = {**road, "object_edid": "WS_Wayshrine", "object_model": "clutter/wayshrine.nif", "tree": "0000BB:Dark_Forests_FULL.esp", "id": "shrine", "score": 40}
    house = {**road, "object_edid": "WhiterunHouse", "object_model": "architecture/whiterun/house.nif", "tree": "0000CC:Dark_Forests_FULL.esp", "id": "house", "score": 30}
    fence = {**road, "object_edid": "FarmFence", "object_model": "architecture/farmhouse/fence.nif", "tree": "0000DD:Dark_Forests_FULL.esp", "id": "fence", "score": 90}
    rock = {**road, "object_edid": "RockCliff01", "object_model": "landscape/rocks/rockcliff01.nif", "tree": "0000EE:Dark_Forests_FULL.esp", "id": "rock", "score": 80}
    assert clip_group(road) == "roads"
    assert clip_group(shrine) == "wayshrines"
    assert clip_group(house) == "buildings"
    assert clip_group(fence) is None
    assert clip_group(rock) is None
    preferred = {"kind": "navmesh obstruction", "navmesh_classes": ["preferred path"], "navmesh_hits": [{}, {}],
                 "trunk_radius_units": 16.2, "tree": "0000FF:Dark_Forests_FULL.esp", "tree_provider": "Dark_Forests_FULL.esp",
                 "confidence": "medium", "dark_forests": True, "score": 20, "id": "path", "worldspace_name": "Tamriel", "cell": [3, 4]}
    door = {**preferred, "navmesh_classes": ["door or portal"], "tree": "000111:Dark_Forests_FULL.esp", "id": "door", "score": 10}
    floating = {"kind": "floating", "delta_units": 180.5, "land_height_last_changed_by": "Changed.esp", "tree": "000122:Dark_Forests_FULL.esp",
                "tree_provider": "Dark_Forests_FULL.esp", "confidence": "high", "dark_forests": True, "score": 180, "id": "float",
                "worldspace_name": "Tamriel", "cell": [5, 6]}
    buried = {**floating, "kind": "buried", "delta_units": -90, "tree": "000133:Dark_Forests_FULL.esp", "id": "buried", "score": 90}
    report = {"schema": 3, "inputs": {"schema": 3, "plugins": []}, "counts": {"findings": 7},
              "findings": [road, shrine, house, fence, rock, preferred, door, floating, buried]}
    model = page_model(report, [])
    rows = [row for section in model["sections"] for row in section["rows"]]
    assert {row["id"] for row in rows} == {"road", "shrine", "house", "path", "door", "float", "buried"}
    assert rows[0]["region"] == "Skyrim"
    assert rows[0]["tree_provider"] == "Dark_Forests_FULL.esp"
    assert rows[0]["cell"] == [1, 2]
    page = render_page(model)
    assert "Roads and bridges" in page
    assert "Walking routes" in page
    assert "Import approvals.json" in page
    assert "Enlarge case image" in page
    assert "FarmFence" not in page
    assert "RockCliff01" not in page
    assert 'download = "approvals.json"' in page
    assert "No frames captured yet." in page


def test_approval_overlay_sets_only_named_references():
    from tree_clipping import apply_approvals
    stamp = {"schema": 3}
    lists = [{"inputs": stamp, "references": [{"tree": "0000AA:Dark_Forests_FULL.esp", "approved": False},
                                              {"tree": "0000BB:Dark_Forests_FULL.esp", "approved": True}]},
             {"inputs": stamp, "references": [{"tree": "0000CC:Dark_Forests_FULL.esp", "approved": False}]}]
    apply_approvals(lists, {"schema": 3, "inputs": stamp, "disable": ["0000AA:Dark_Forests_FULL.esp"], "navcut": []})
    assert [row["approved"] for row in lists[0]["references"]] == [True, False]
    assert lists[1]["references"][0]["approved"] is False
    try:
        apply_approvals(lists, {"schema": 3, "inputs": stamp, "disable": ["missing"], "navcut": []})
    except ValueError as error:
        assert "not in the list" in str(error)
    else:
        raise AssertionError("unknown reference was accepted")


def test_frame_plan_moves_only_the_free_camera_after_attaching_the_reference():
    from tree_frames import commands, plan_rows
    row = {"id": "tree-clipping-01", "case": "road", "cell": [0, 0], "judge": "trunk clipping",
           "camera": {"position": [5000, -100, 200], "yaw_degrees": -45.0, "pitch_degrees": 20.0}}
    calls = commands(row)
    assert [tool for tool, _ in calls if tool == "input"] == []
    assert not any("player.setpos" in params.get("command", "") or params.get("command", "").startswith("cow ")
                   for _, params in calls)
    assert ("camera", {"action": "drive", "x": 5000, "y": -100, "z": 200,
                       "yaw": math.radians(-45), "pitch": math.radians(20)}) in calls
    planned = plan_rows({"rows": [row]}, [{"id": "road", "worldspace_name": "Tamriel"}])
    assert planned[0]["edid"] == "Tamriel"
    try:
        plan_rows({"rows": [row]}, [{"id": "road", "worldspace_name": None}])
    except ValueError as error:
        assert "editor id" in str(error)
    else:
        raise AssertionError("missing world editor id was accepted")


def test_review_frames_cover_each_case_from_two_angles():
    from tree_frames import review_camera_rows
    finding = {"id": "road", "tree": "000001:fixture.esp", "kind": "trunk clipping",
               "object_edid": "RoadStraight", "worldspace": "world", "worldspace_name": "Tamriel",
               "cell": [0, 0], "tree_position": [0, 0, 100], "contact_point": [20, 30, 40],
               "confidence": "high", "dark_forests": True, "score": 10}
    report = {"schema": 3, "inputs": {}, "findings": [finding]}
    rows = review_camera_rows(report)["rows"]
    assert len(rows) == 2
    assert {row["case"] for row in rows} == {"road"}
    assert rows[0]["camera"]["position"] != rows[1]["camera"]["position"]
    assert rows[0]["target"] == rows[1]["target"] == [20, 30, 136]
    overrides = {"review-road-a": {"target": [20, 30, 120], "position": [140, -90, 180]}}
    adjusted = review_camera_rows(report, camera_overrides=overrides)["rows"]
    assert adjusted[0]["camera"]["position"] == [140, -90, 180]
    assert adjusted[0]["target"] == [20, 30, 120]
    assert adjusted[1] == rows[1]


def test_frames_keep_manifest_case_and_use_sibling_paths(tmp_path):
    import json
    from tree_review import attach_cases, load_frames
    folder = tmp_path / "frames-review"
    folder.mkdir()
    (folder / "review-a.png").write_bytes(b"image bytes are not read by the page generator")
    (folder / "manifest.json").write_text(json.dumps({"rows": [
        {"id": "review-a", "case": "road", "angle": "Second angle", "caption": "Tree at the green cross"}]}))
    frames = attach_cases(load_frames(folder), {"rows": []})
    assert frames == [{"id": "review-a", "case": "road", "caption": "Tree at the green cross",
                       "src": "frames-review/review-a.png", "target": None, "angle": "Second angle"}]
    (folder / "manifest.json").write_text(json.dumps({"unavailable_cases": ["road"], "rows": [
        {"id": "review-a", "case": "road", "angle": "Second angle"}]}))
    assert load_frames(folder) == []


def test_capture_pose_requires_planned_height_and_free_camera():
    from tree_frames import pose_landed
    row = {"camera": {"position": [10, 20, 300], "yaw_degrees": 0, "pitch_degrees": 0}}
    actual = {"camX": 10, "camY": 20, "camZ": 300, "camYaw": 0, "camPitch": 0, "freeCam": True}
    assert pose_landed(row, actual)
    assert not pose_landed(row, {**actual, "camZ": 150})
    assert not pose_landed(row, {**actual, "freeCam": False})


def test_disabled_and_parked_references_never_become_findings():
    from tree_clipping import clipping_findings, exclusion_counts, nav_findings
    for flags, height in ((0x800, 200), (0, -30000), (0x800, -30000)):
        state = terrain_state()
        ref = next(iter(state["refs"].values()))
        ref["flags"], ref["position"][2] = flags, height
        state["bases"][ref["base"]]["model"] = "tree.nif"
        state["nav"] = {}
        profiles = {ref["base"]: {"root_offset": 0, "mad": 0, "samples": 20}}
        terrain, coverage = terrain_findings(state, coordinates(state), profiles, 48)
        assert terrain == []
        assert coverage.get("excluded-disabled", 0) == int(bool(flags & 0x800))
        assert coverage.get("excluded-parked", 0) == int(height <= -30000)
        clips, trunks, _ = clipping_findings(state, coordinates(state), None)
        assert clips == [] and trunks == {}
        nav, _ = nav_findings(state, coordinates(state), {ref["key"]: {}}, None)
        assert nav == []
        assert exclusion_counts([ref]) == {"excluded-disabled": int(bool(flags & 0x800)),
                                           "excluded-parked": int(height <= -30000), "excluded-generated": 0}

    state = terrain_state()
    ref = next(iter(state["refs"].values()))
    profiles = {ref["base"]: {"root_offset": 0, "mad": 0, "samples": 20}}
    assert len(terrain_findings(state, coordinates(state), profiles, 48)[0]) == 1


def test_capture_dismisses_queued_message_chain_and_combat_overlay():
    from tree_frames import dismiss_boxes
    menus = iter([{"messageBoxOpen": True, "cancelIndex": 1},
                  {"messageBoxOpen": True, "cancelIndex": -1},
                  {"messageBoxOpen": False, "blockedBy": [{"name": "CombatAlertOverlayMenu"}]}])
    calls = []

    def invoke(tool, args, label):
        calls.append((tool, args))
        return next(menus) if tool == "menu" and args["action"] == "describe" else {}

    dismiss_boxes(invoke, "fixture")
    assert [args["index"] for tool, args in calls if tool == "menu" and args["action"] == "accept"] == [1, 0]
    assert ("menu", {"action": "close", "name": "CombatAlertOverlayMenu"}) in calls


@pytest.mark.parametrize("generated", ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"])
def test_source_placements_uses_last_non_generated_override(monkeypatch, generated):
    import tree_clipping as audit
    from pathlib import Path
    state = terrain_state()
    ref = next(iter(state["refs"].values()))
    identity = ref["key"]
    ref["plugin"], ref["position"] = generated, [200, 200, 200]
    sources = {name: {**ref, "plugin": name, "position": position}
               for name, position in (("Dark_Forests_FULL.esp", [10, 20, 30]), ("Reviewed.esp", [40, 50, 60]))}

    class Record:
        type = "REFR"
        fid = 3

    monkeypatch.setattr(audit, "records", lambda path, wanted: [(Record(), None, None)])
    monkeypatch.setattr(audit, "key", lambda fid, masters: identity)
    monkeypatch.setattr(audit, "refrow", lambda record, masters, plugin, world, cell: dict(sources[plugin]))
    comparison = audit.source_placements(state, [Path(name) for name in (*sources, generated)])
    assert state["refs"][identity]["position"] == [40, 50, 60]
    assert comparison[identity] == {"placement_source": "Reviewed.esp", "placement_winner": generated,
                                     "source_position": [40, 50, 60], "generated_position": [200, 200, 200],
                                     "stale_dyndolod": True}


@pytest.mark.parametrize("generated", ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"])
def test_build_refuses_generated_origins_and_generated_winners(generated):
    from tree_clipping import validate_source_targets
    for identity, plugin in ((f"000001:{generated}", "Source.esp"), ("000001:Source.esp", generated)):
        with pytest.raises(ValueError):
            validate_source_targets({"refs": {identity: {"plugin": plugin}}}, [{"tree": identity}])
    validate_source_targets({"refs": {"000001:Source.esp": {"plugin": "Reviewed.esp"}}}, [{"tree": "000001:Source.esp"}])


@pytest.mark.parametrize("generated", ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"])
def test_generated_origins_are_excluded_from_findings(generated):
    from tree_clipping import excluded_reference, exclusion_counts
    ref = {"key": f"000001:{generated}", "flags": 0, "position": [0, 0, 0]}
    assert excluded_reference(ref)
    assert exclusion_counts([ref])["excluded-generated"] == 1


def test_frame_resume_rejects_a_changed_source_camera(tmp_path):
    from tree_frames import FRAME_VERSION, completed_frames
    (tmp_path / "view.png").touch()
    old = {"id": "view", "camera": {"position": [1, 2, 3]}}
    previous = {"version": FRAME_VERSION, "rows": [old]}
    assert completed_frames(previous, [{"row": old}], tmp_path) == {"view"}
    changed = {**old, "camera": {"position": [4, 5, 6]}}
    assert completed_frames(previous, [{"row": changed}], tmp_path) == set()


def test_subject_labels_do_not_call_static_objects_trees():
    from tree_review import display_row, subject_label
    assert subject_label({"model": r"DLC02\Landscape\DLC2FireCraterRound.nif"}) == "Fire crater round"
    assert subject_label({"name": "Fire crater", "edid": "DLC2FireCraterRound"}) == "Fire crater"
    row = display_row({"id": "crater", "tree": "29E6CB:dark_forests_solstheim.esp", "object_kind": "STAT",
                       "model": r"DLC02\Landscape\DLC2FireCraterRound.nif", "placement_source": "Dark_Forests_Solstheim.esp",
                       "placement_winner": "DynDOLOD.esp", "stale_dyndolod": True}, "disable")
    assert row["object_kind"] == "STAT" and row["object_label"] == "Fire crater round"
    assert row["placement_source"] == "Dark_Forests_Solstheim.esp"
    assert row["placement_winner"] == "DynDOLOD.esp"
    assert row["stale_dyndolod"]


def test_build_rejects_recorded_move_intent():
    import pytest
    from tree_clipping import apply_approvals
    with pytest.raises(ValueError, match="builder cannot apply position fixes"):
        apply_approvals([], {"schema": 3, "actions": {"floating": {"tree": "000001:source.esp", "action": "move"}}})


def test_review_keeps_all_findings_and_actions_for_each_reference():
    from tree_review import page_model
    shared = {"tree": "03ED9D:skyrim.esm", "tree_provider": "Dark_Forests_FULL.esp",
              "dark_forests": True, "confidence": "high", "score": 100,
              "worldspace_name": "Tamriel", "cell": [-9, 17]}
    roof = {**shared, "id": "roof", "kind": "trunk clipping", "object_edid": "ShackRoofSide04",
            "object": "1AAFF1:akskyrimunderground.esm", "object_provider": "AKSkyrimUnderground.esm",
            "object_model": "Architecture/ShackKit/ShackRoofSide04.nif", "disable_candidate": True}
    path = {**shared, "id": "path", "kind": "navmesh obstruction",
            "navmesh_classes": ["preferred path"], "navcut_candidate": True}
    rock = {**roof, "id": "rock", "object_edid": "RockCliff", "object_model": "Landscape/Rock.nif"}
    model = page_model({"schema": 3, "inputs": {}, "findings": [roof, path, rock]}, [])
    rows = [row for section in model["sections"] for row in section["rows"]]
    assert {row["id"] for row in rows} == {"roof", "path"}
    for row in rows:
        assert {finding["id"] for finding in row["findings"]} == {"roof", "path", "rock"}
        assert any("ShackRoofSide04" in finding["other"] and "AKSkyrimUnderground.esm" in finding["other"]
                   for finding in row["findings"])
    assert model["allowed"] == {"disable": [shared["tree"]], "navcut": [shared["tree"]]}


def test_reference_move_checks_worldspace_and_position():
    import pytest
    from tree_frames import move_to_reference
    row = {"id": "view", "tree": "03ED9D:skyrim.esm", "worldspace_name": "Tamriel",
           "reference_position": [100, 200, 300], "cell": [0, 0]}
    calls = []
    scene = {"worldspace": {"editorId": "Tamriel"}, "position": [100, 200, 300]}

    def invoke(tool, params, label):
        calls.append((tool, params))
        if tool == "inspect":
            return scene
        return {"returned": 0}

    move_to_reference(invoke, row)
    assert any(params == {"command": "player.moveto 0003ED9D", "capture": True} for _, params in calls)
    scene["position"] = [9000, 200, 300]
    with pytest.raises(RuntimeError, match="did not attach"):
        move_to_reference(invoke, row)
    scene["worldspace"] = {"editorId": "WrongWorld"}
    with pytest.raises(RuntimeError, match="wrong worldspace"):
        move_to_reference(invoke, row)


def test_door_triangle_never_gets_a_navcut_even_from_an_old_list():
    import pytest
    from tree_clipping import door_triangle, navcut_candidates, validate_navcuts
    from tree_review import page_model
    row = {"id": "mushroom", "tree": "066D99:dark_forests_full.esp", "kind": "navmesh obstruction",
           "object_kind": "TREE", "navmesh_classes": ["door or portal"], "trunk": {},
           "confidence": "medium", "dark_forests": True, "score": 850,
           "navmesh_hits": [{"triangle": 505, "flags": "0x0C00", "classes": ["door or portal"]}]}
    safe = {**row, "id": "safe", "tree": "000001:fixture.esp", "navmesh_classes": ["preferred path"],
            "navmesh_hits": [{"triangle": 506, "flags": "0x0040", "classes": ["preferred path"]}]}
    linked = {**row, "id": "linked", "tree": "000002:fixture.esp",
              "navmesh_hits": [{"triangle": 507, "flags": "0x0000", "classes": ["door or portal"]}]}
    assert door_triangle(row) and door_triangle(linked) and not door_triangle(safe)
    assert [item["tree"] for item in navcut_candidates([row, safe, linked])] == [safe["tree"]]
    with pytest.raises(ValueError, match="door triangle"):
        validate_navcuts([{"tree": row["tree"], "approved": True}], [row, safe])
    validate_navcuts([{"tree": safe["tree"]}], [row, safe])
    model = page_model({"schema": 3, "inputs": {}, "findings": [row, safe, linked]}, [])
    assert model["allowed"]["navcut"] == [safe["tree"]]
    assert row["tree"] in model["allowed"]["disable"]
    shown = next(item for section in model["sections"] for item in section["rows"] if item["id"] == row["id"])
    assert shown["door_triangle"]


def test_disable_eligibility_is_independent_of_the_suggested_fix():
    import pytest
    from tree_clipping import disable_candidates, validate_disables
    from tree_review import page_model
    shared = {"kind": "navmesh obstruction", "navmesh_classes": ["preferred path"], "confidence": "medium",
              "dark_forests": True, "score": 10, "disable_candidate": False}
    safe = {**shared, "id": "safe", "tree": "000001:fixture.esp"}
    quest = {**shared, "id": "quest", "tree": "000002:fixture.esp"}
    safety = {safe["tree"]: "", quest["tree"]: "used by a quest"}
    candidates = disable_candidates([safe, quest], safety)
    assert [row["tree"] for row in candidates] == [safe["tree"]]
    validate_disables(candidates, safety)
    with pytest.raises(ValueError, match="used by a quest"):
        validate_disables([{"tree": quest["tree"]}], safety)
    model = page_model({"schema": 3, "inputs": {}, "findings": [safe, quest]}, [])
    assert model["allowed"]["disable"] == [safe["tree"]]
    shown = next(row for section in model["sections"] for row in section["rows"] if row["id"] == "quest")
    assert shown["disable_blocked_reason"] == "used by a quest"


def test_external_formlist_readers_use_winning_scripts_and_configs(tmp_path, monkeypatch):
    import script_conflicts
    from tree_clipping import external_formlist_readers
    from test_tree_patch import group, rec, sub
    plugin = tmp_path / "Fixture.esm"
    plugin.write_bytes(rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 2, 0x900)), 1)
                       + group(b"FLST", 0, [
                           rec("FLST", 5, sub("EDID", b"TreeList\0")+sub("LNAM", struct.pack("<I", 1))),
                           rec("FLST", 6, sub("EDID", b"NestedTreeList\0")+sub("LNAM", struct.pack("<I", 5)))]))
    lower, winner = tmp_path / "lower", tmp_path / "winner"
    lower.mkdir()
    winner.mkdir()
    (lower / "trees_SWAP.ini").write_text("TreeList", encoding="utf-8")
    (winner / "trees_SWAP.ini").write_text("", encoding="utf-8")
    (winner / "trees.json").write_text('{"forms": "NestedTreeList"}', encoding="utf-8")
    monkeypatch.setattr(script_conflicts, "release", lambda *_: {"archives": [], "roots": [("lower", lower), ("winner", winner)]})
    found = external_formlist_readers([plugin], ["000001:fixture.esm"], tmp_path, "fixture")
    assert found["readers"] == {"000006:fixture.esm": ["trees.json"]}
    assert all(str(lower) not in item[1] for item in found["inputs"])
    (winner / "trees.json").write_text("{}", encoding="utf-8")
    changed = external_formlist_readers([plugin], ["000001:fixture.esm"], tmp_path, "fixture")
    assert changed["readers"] == {}
    assert changed["inputs"] != found["inputs"]
