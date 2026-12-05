"""Synthetic behavior checks. Run python -m pytest tools/audit/test_tree_clipping.py."""
import math
import struct

import numpy as np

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
    page = render_page(page_model(report, []))
    assert "Trunk clipping into roads" in page
    assert "Trunk clipping into wayshrines" in page
    assert "Trunk clipping into buildings" in page
    assert "Trees on preferred paths" in page
    assert "Trees on doors and portals" in page
    assert "Floating trees" in page
    assert "Buried trees" in page
    assert "FarmFence" not in page
    assert "RockCliff01" not in page
    assert 'type="checkbox" checked' not in page
    assert page.count('type="checkbox"') == 7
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


def test_frame_plan_positions_by_console_at_the_camera_cell():
    from tree_frames import commands, plan_rows
    row = {"id": "tree-clipping-01", "case": "road", "cell": [0, 0], "judge": "trunk clipping",
           "camera": {"position": [5000, -100, 200], "yaw_degrees": -45.0, "pitch_degrees": 20.0}}
    calls = commands(row, "Tamriel")
    assert [tool for tool, _ in calls if tool == "input"] == []
    assert ("console", {"command": "cow Tamriel 1 -1", "capture": True}) in calls
    assert ("console", {"command": "player.setpos x 5000", "capture": True}) in calls
    assert ("console", {"command": "player.setpos z 72.0", "capture": True}) in calls
    planned = plan_rows({"rows": [row]}, [{"id": "road", "worldspace_name": "Tamriel"}])
    assert planned[0]["edid"] == "Tamriel"
    try:
        plan_rows({"rows": [row]}, [{"id": "road", "worldspace_name": None}])
    except ValueError as error:
        assert "editor id" in str(error)
    else:
        raise AssertionError("missing world editor id was accepted")
