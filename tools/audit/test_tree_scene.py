"""Case-local scene behavior with small geometry and a native NIF filter fixture."""
import hashlib
import io
import json
import math

import numpy as np
import pytest

from landscape_seams import ROOT
from test_tree_clipping import box
import tree_scene
from tree_geometry import Geometry


class FixtureGeometry:
    errors = {}

    def __init__(self):
        self.models = {
            "tree.nif": {"scene_tree": box([0, 0, 0], [10, 10, 20]),
                         "scene_canopy": np.array([[[0, 0, 25], [10, 0, 25], [0, 10, 25]]]),
                         "scene_shapes": np.asarray("[]")},
            "road.nif": {"scene_tree": np.array([[[-600, -100, 0], [600, -100, 0], [0, 600, 0]]]),
                         "scene_canopy": np.empty((0, 3, 3)), "scene_shapes": np.asarray("[]")}}
        self.sources = {"meshes\\"+name: {"sha256": hashlib.sha256(name.encode()).hexdigest(), "provider": "fixture"}
                        for name in self.models}

    def load(self, model):
        return self.models[model]


def fixture_scene(monkeypatch):
    world = "000001:fixture.esm"
    ref = {"key": "000002:fixture.esm", "base": "000003:fixture.esm", "world": world,
           "position": [1000., 2000., 10.], "rotation": [0, 0, math.pi/2], "scale": 2., "flags": 0, "plugin": "DynDOLOD.esp"}
    road = {**ref, "key": "000004:fixture.esm", "base": "000005:fixture.esm", "rotation": [0, 0, 0], "scale": 1.}
    far = {**road, "key": "000006:fixture.esm", "position": [10000., 2000., 0.]}
    cell = {"key": "000007:fixture.esm", "world": world, "grid": [0, 0], "deleted": False}
    nav = {"world": world, "vertices": [[300., 1400., 0.], [1700., 1400., 0.], [1000., 2700., 0.],
                                       [1000., 2000., 999.], [1010., 2000., 999.], [1000., 2010., 999.]],
           "triangles": [[0, 1, 2, 0, 0, 0, 0x40, 0], [3, 4, 5, 0, 0, 0, 8, 0]]}
    state = {"refs": {r["key"]: r for r in (ref, road, far)},
             "bases": {ref["base"]: {"kind": "TREE", "model": "tree.nif", "bounds": [0, 0, 0, 10, 10, 25]},
                       road["base"]: {"kind": "STAT", "model": "road.nif", "edid": "FixtureRoad", "bounds": [-600, -100, 0, 600, 600, 0]}},
             "cells": {cell["key"]: cell}, "lands": {cell["key"]: {"heights": [0.]*1089}},
             "worlds": {world: {}}, "nav": {"fixture-nav": nav}, "df_original": {}}
    geometry = FixtureGeometry()
    pinned = {"meshes\\tree.nif": dict(geometry.sources["meshes\\tree.nif"])}
    monkeypatch.setattr(tree_scene, "_load_audit", lambda out: (state, geometry, pinned))
    case = {"id": "fixture", "tree": ref["key"], "tree_position": ref["position"], "kind": "trunk clipping",
            "disable_candidate": True, "contact_point": [1005., 1995., 20.]}
    return state, geometry, case


def load_scene(tmp_path, case):
    paths = tree_scene.build_scenes(tmp_path, [case])
    assert paths == {case["id"]: tmp_path / "scenes" / f"{case['id']}.json"}
    return json.loads(paths[case["id"]].read_text(encoding="utf-8"))


def unpack(part):
    return np.asarray(part["positions"]).reshape(-1, 3)[np.asarray(part["indices"]).reshape(-1, 3)]


def test_build_scenes_uses_case_local_rotated_scaled_render_geometry(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    scene = load_scene(tmp_path, case)
    assert scene["id"] == "fixture"
    assert scene["origin"] == [1000., 2000., 10.]
    vertices = np.asarray(scene["tree"]["positions"]).reshape(-1, 3)
    assert np.allclose(vertices.min(axis=0), [0., -20., 0.])
    assert np.allclose(vertices.max(axis=0), [20., 0., 40.])
    assert [0., -20., 0.] in vertices.tolist()
    assert [20., 0., 0.] in vertices.tolist()
    assert scene["contact"] == [[5., -5., 10.]]
    assert scene["markers"] == [{"kind": "contact", "position": [5., -5., 10.], "label": "Measured mesh intersection"}]
    assert scene["fix"] == {"kind": "disable", "position": None}


def test_square_clips_terrain_objects_and_navmesh_without_changing_heights(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    scene = load_scene(tmp_path, case)
    assert len(scene["objects"]) == 1
    assert scene["objects"][0]["kind"] == "road"
    assert scene["objects"][0]["label"] == "fixture.esm:000004 FixtureRoad road.nif"
    assert scene["objects"][0]["audited"] is False
    assert scene["objects"][0]["model"] == "road.nif"
    assert scene["objects"][0]["sha256"] == hashlib.sha256(b"road.nif").hexdigest()
    for part in (scene["terrain"], scene["navmesh"], scene["objects"][0]):
        points = np.asarray(part["positions"]).reshape(-1, 3)
        assert len(points)
        assert np.all(points[:, :2] >= [-512., -532.])
        assert np.all(points[:, :2] <= [532., 512.])
    terrain = np.asarray(scene["terrain"]["positions"]).reshape(-1, 3)
    assert np.allclose(terrain[:, :2].min(axis=0), [-512., -532.])
    assert np.allclose(terrain[:, :2].max(axis=0), [532., 512.])
    assert np.all(terrain[:, 2] == -10.)
    assert np.all(np.asarray(scene["navmesh"]["positions"]).reshape(-1, 3)[:, 2] == -10.)


def test_triangle_bounding_box_overlap_alone_does_not_include_an_object(tmp_path, monkeypatch):
    state, geometry, case = fixture_scene(monkeypatch)
    geometry.models["road.nif"]["scene_tree"] = np.array([[[500., 600., 0.], [600., 500., 0.], [600., 600., 0.]]])
    state["bases"]["000005:fixture.esm"]["bounds"] = [500, 500, 0, 600, 600, 0]
    scene = load_scene(tmp_path, case)
    assert scene["objects"] == []


@pytest.mark.parametrize("kind,position,expected", [
    ("move", [1000., 2000., -30.], [0., 0., -40.]),
    ("navcut", None, None), ("none", None, None), ("disable", None, None)])
def test_fix_uses_the_proposed_action_and_local_position(tmp_path, monkeypatch, kind, position, expected):
    _, _, case = fixture_scene(monkeypatch)
    case["fix"] = {"kind": kind, "position": position}
    assert load_scene(tmp_path, case)["fix"] == {"kind": kind, "position": expected}


def test_floating_marks_rendered_root_and_measured_terrain_not_contact(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    case.pop("contact_point")
    case.update(kind="floating", terrain_height=0., delta_units=20., proposed_action="move")
    scene = load_scene(tmp_path, case)
    assert scene["contact"] == []
    markers = {m["kind"]: m["position"] for m in scene["markers"]}
    assert markers["root"] == [0., 0., 10.]
    assert markers["terrain"] == [0., 0., -10.]
    assert markers["root"][2]-markers["terrain"][2] == case["delta_units"]
    assert scene["fix"] == {"kind": "move", "position": [0., 0., -20.]}


def test_navmesh_footprint_is_an_estimate_not_contact(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    case.pop("contact_point")
    case.update(kind="navmesh obstruction", footprint_center=[1005., 1995., 0.])
    scene = load_scene(tmp_path, case)
    assert scene["contact"] == []
    assert scene["markers"][0]["kind"] == "footprint"
    assert scene["markers"][0]["position"] == [5., -5., -10.]
    assert scene["fix"] == {"kind": "navcut", "position": None}


def test_caps_are_reported_and_keep_the_measured_contact_triangle(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    case["contact_point"] = [1000., 2000., 10.]
    monkeypatch.setattr(tree_scene, "TREE_TRIANGLES", 2)
    monkeypatch.setattr(tree_scene, "OBJECT_TRIANGLES", 2)
    scene = load_scene(tmp_path, case)
    assert len(scene["tree"]["indices"]) <= 6
    assert len(scene["objects"][0]["indices"]) <= 6
    assert any("tree: capped 12 triangles" in note for note in scene["notes"])
    assert any("FixtureRoad" in note and "capped" in note for note in scene["notes"])
    triangles = unpack(scene["tree"])
    assert np.any(np.all(triangles == [0., 0., 0.], axis=2))


def test_empty_parts_remain_present_and_review_list_selects_fix(tmp_path, monkeypatch):
    state, geometry, case = fixture_scene(monkeypatch)
    state["nav"] = {}
    state["lands"] = {}
    state["refs"] = {case["tree"]: state["refs"][case["tree"]]}
    geometry.models["tree.nif"]["scene_canopy"] = np.empty((0, 3, 3))
    case["list"] = "navcut"
    scene = load_scene(tmp_path, case)
    assert scene["canopy"] == scene["terrain"] == scene["navmesh"] == {"positions": [], "indices": []}
    assert scene["objects"] == []
    assert scene["fix"]["kind"] == "navcut"


def test_native_render_filter_preserves_all_existing_audit_arrays(tmp_path):
    source = tmp_path / "tree.nif"

    class Assets:
        def asset(self, name):
            return "native fixture", source.read_bytes()

    geometry = Geometry(Assets(), ROOT / ".scratch/clipping")
    from pyn.pynifly import PynBufferTypes
    nif = geometry.reader()
    vertices = [(0., 0., 0.), (10., 0., 0.), (0., 10., 0.)]
    try:
        nif.initialize("SKYRIMSE", str(source), root_type="BSFadeNode", root_name="FixtureTree")
        for name in ("Trunk", "Tree_LOD1", "Collision", "Hidden"):
            shape = nif.createShapeFromData(name, vertices, [(0, 1, 2)], [(0, 0)]*3, [(0, 0, 1)]*3,
                                            use_type=PynBufferTypes.BSTriShapeBufType, parent=nif.root)
            if name == "Hidden":
                shape.flags = shape.flags | 1
        nif.save()
    finally:
        nif.close()
    mesh = geometry.load("tree.nif")
    assert mesh is not None, geometry.errors
    assert np.array_equal(mesh["opaque"], np.array([vertices]*4))
    assert np.array_equal(mesh["wood"], np.array([vertices]))
    assert mesh["canopy"].shape == (0, 3, 3)
    assert mesh["collision_points"].shape == (0, 3)
    assert np.array_equal(mesh["bounds"], [[0., 0., 0.], [10., 10., 0.]])
    assert np.array_equal(mesh["scene_tree"], np.array([vertices]))
    assert mesh["scene_canopy"].shape == (0, 3, 3)
    metadata = json.loads(str(mesh["scene_shapes"]))
    assert {s["name"]: s["excluded"] for s in metadata} == {"Trunk": None, "Tree_LOD1": "LOD", "Collision": "collision", "Hidden": "hidden"}


@pytest.mark.parametrize("kind,filename", [("THREE", "three.module.js"), ("ORBIT", "OrbitControls.js")])
def test_vendor_module_downloads_once_and_verifies_cached_bytes(tmp_path, monkeypatch, kind, filename):
    data = b"export const REVISION = 'fixture';"
    module = getattr(tree_scene, f"{kind.lower()}_module")
    url = getattr(tree_scene, f"{kind}_URL")
    monkeypatch.setattr(tree_scene, "ROOT", tmp_path)
    monkeypatch.setattr(tree_scene, f"{kind}_SHA256", hashlib.sha256(data).hexdigest())
    calls = []

    def download(url, timeout):
        calls.append(url)
        return io.BytesIO(data)

    monkeypatch.setattr(tree_scene.urllib.request, "urlopen", download)
    first = module()
    assert first == tmp_path / ".scratch/vendor/three" / tree_scene.THREE_VERSION / filename
    assert first.read_bytes() == data
    assert module() == first
    assert calls == [url]
    first.write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        module()
    assert calls == [url]


@pytest.mark.parametrize("kind,filename", [("THREE", "three.module.js"), ("ORBIT", "OrbitControls.js")])
def test_vendor_module_rejects_an_unpinned_download(tmp_path, monkeypatch, kind, filename):
    module = getattr(tree_scene, f"{kind.lower()}_module")
    monkeypatch.setattr(tree_scene, "ROOT", tmp_path)
    monkeypatch.setattr(tree_scene.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"wrong module"))
    with pytest.raises(ValueError):
        module()
    assert not (tmp_path / ".scratch/vendor/three" / tree_scene.THREE_VERSION / filename).exists()


def test_changed_audit_mesh_is_rejected(tmp_path, monkeypatch):
    _, geometry, case = fixture_scene(monkeypatch)
    geometry.sources["meshes\\tree.nif"]["sha256"] = "0"*64
    with pytest.raises(ValueError):
        load_scene(tmp_path, case)


def test_audited_neighbor_keeps_provenance_and_rejects_changed_mesh(tmp_path, monkeypatch):
    state, geometry, case = fixture_scene(monkeypatch)
    pins = {name: dict(source) for name, source in geometry.sources.items()}
    monkeypatch.setattr(tree_scene, "_load_audit", lambda out: (state, geometry, pins))
    scene = load_scene(tmp_path, case)
    assert scene["objects"][0]["audited"] is True
    geometry.sources["meshes\\road.nif"]["sha256"] = "0"*64
    with pytest.raises(ValueError):
        load_scene(tmp_path, case)


def test_empty_selection_does_not_require_a_local_audit(tmp_path):
    assert tree_scene.build_scenes(tmp_path, []) == {}


def test_distance_fade_partitions_remain_in_the_audit_and_scene_arrays(tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace

    triangles = [(0, 1, 2)]*3
    vertices = [[0., 0., 0.], [10., 0., 0.], [0., 10., 0.]]
    shape = SimpleNamespace(
        id=1, name="DistanceFadeTrunk", blockname="BSLODTriShape", flags=14, parent=None,
        verts=vertices, tris=triangles, textures={}, has_alpha_property=False,
        transform=SimpleNamespace(rotation=np.eye(3), scale=1., translation=np.zeros(3)))

    class Assets:
        def asset(self, name):
            return "distance-fade reader fixture", b"distance-fade reader fixture"

    geometry = Geometry(Assets(), tmp_path, ROOT / ".scratch/clipping/pynifly/io_scene_nifly")
    geometry.reader = lambda path: nullcontext(SimpleNamespace(shapes=[shape], nodes={}))
    mesh = geometry.load("distance-fade.nif")
    assert mesh is not None, geometry.errors
    assert np.array_equal(mesh["opaque"], np.array([vertices]*3))
    assert np.array_equal(mesh["scene_tree"], mesh["opaque"])
    metadata = json.loads(str(mesh["scene_shapes"]))
    assert metadata == [{"name": "DistanceFadeTrunk", "block": "BSLODTriShape", "part": "tree", "triangles": 3, "excluded": None}]


@pytest.mark.parametrize("has_stem", [True, False])
def test_alpha_only_reference_keeps_its_audit_stem_or_full_render_geometry(tmp_path, monkeypatch, has_stem):
    _, geometry, case = fixture_scene(monkeypatch)
    model = geometry.models["tree.nif"]
    stem = model["scene_tree"]
    model["scene_canopy"] = np.concatenate((stem, model["scene_canopy"]))
    model["scene_tree"] = np.empty((0, 3, 3))
    geometry.trunk = lambda model: {"triangles": stem} if has_stem else None
    scene = load_scene(tmp_path, case)
    assert len(scene["tree"]["indices"]) == (36 if has_stem else 39)
    assert len(scene["canopy"]["indices"]) == (3 if has_stem else 0)
    assert any("alpha-tested" in note.lower() for note in scene["notes"])


def test_root_calibration_outside_mesh_is_labelled_as_a_nearest_point(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    case.pop("contact_point")
    case.update(kind="floating", terrain_height=0., delta_units=100.)
    scene = load_scene(tmp_path, case)
    root = next(marker for marker in scene["markers"] if marker["kind"] == "root")
    assert root["position"][2] == 40.
    assert "calibrated height outside mesh" in root["label"]
    assert scene["contact"] == []


def test_scene_coordinates_use_hundredths_and_triangle_indices_are_integers(tmp_path, monkeypatch):
    _, geometry, case = fixture_scene(monkeypatch)
    geometry.models["tree.nif"]["scene_tree"] += [0.001234, 0.002345, 0.003456]
    case["contact_point"] = [1005.123456, 1995.123456, 20.123456]
    case["fix"] = {"kind": "move", "position": [1000.123456, 2000.123456, 10.123456]}
    scene = load_scene(tmp_path, case)
    assert scene["origin"] == case["tree_position"]
    assert scene["contact"] == [[5.12, -4.88, 10.12]]
    assert scene["markers"][0]["position"] == [5.12, -4.88, 10.12]
    assert scene["fix"]["position"] == [0.12, 0.12, 0.12]
    for part in (scene["tree"], scene["canopy"], scene["terrain"], scene["navmesh"], *scene["objects"]):
        assert all(value == round(value, 2) for value in part["positions"])
        assert all(type(index) is int for index in part["indices"])


@pytest.mark.parametrize("kind", ["TREE", "STAT", "FLOR"])
def test_subject_preserves_type_name_and_dark_forests_placement_source(tmp_path, monkeypatch, kind):
    state, _, case = fixture_scene(monkeypatch)
    ref = state["refs"][case["tree"]]
    state["bases"][ref["base"]].update(kind=kind, edid="FixtureSubject", name="Fixture subject")
    state["df_original"][ref["key"]] = {"plugin": "Dark_Forests_Solstheim.esp"}
    scene = load_scene(tmp_path, case)
    assert scene["subject"] == {
        "type": kind, "edid": "FixtureSubject", "name": "Fixture subject", "model": "tree.nif",
        "placement_source": "Dark_Forests_Solstheim.esp", "placement_winner": "DynDOLOD.esp"}


def test_subject_uses_reference_origin_without_a_dark_forests_source_and_keeps_missing_names_null(tmp_path, monkeypatch):
    _, _, case = fixture_scene(monkeypatch)
    scene = load_scene(tmp_path, case)
    assert scene["subject"]["placement_source"] == "fixture.esm"
    assert scene["subject"]["placement_winner"] == "DynDOLOD.esp"
    assert scene["subject"]["edid"] is None
    assert scene["subject"]["name"] is None


def test_source_position_scene_keeps_case_placement_provenance(tmp_path, monkeypatch):
    state, _, case = fixture_scene(monkeypatch)
    ref = state["refs"][case["tree"]]
    ref.update(position=[1200., 1800., 20.], plugin="SourcePlacement.esp")
    state["df_original"][ref["key"]] = {"plugin": "Dark_Forests_Solstheim.esp"}
    case.pop("contact_point")
    case.update(tree_position=[1200., 1800., 20.], placement_source="LastSourcePlacement.esp", placement_winner="DynDOLOD.esp")
    scene = load_scene(tmp_path, case)
    assert scene["origin"] == [1200., 1800., 20.]
    assert scene["subject"]["placement_source"] == "LastSourcePlacement.esp"
    assert scene["subject"]["placement_winner"] == "DynDOLOD.esp"


@pytest.mark.parametrize("changed_plugin", [False, True])
def test_snapshot_source_placements_use_verified_pinned_plugins_once(tmp_path, monkeypatch, changed_plugin):
    import gzip

    load_audit = tree_scene._load_audit
    state, geometry, case = fixture_scene(monkeypatch)
    monkeypatch.setattr(tree_scene, "_load_audit", load_audit)
    source_position = [1200., 1800., 20.]
    case.pop("contact_point")
    case.update(tree_position=source_position, placement_source="SourcePlacement.esp", placement_winner="DynDOLOD.esp")
    second = {**case, "id": "second"}
    with gzip.open(tmp_path / "record-snapshot.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(state, stream)
    pinned_paths = [tmp_path / "Second.esm", tmp_path / "First.esm"]
    for path in pinned_paths:
        path.write_bytes(path.name.encode())
    stamp = {"plugins": [{"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in pinned_paths]}
    monkeypatch.setattr(tree_scene, "ROOT", tmp_path)
    (tmp_path / "record-inputs.json").write_text(json.dumps(stamp), encoding="utf-8")
    pins = {"meshes\\tree.nif": dict(geometry.sources["meshes\\tree.nif"])}
    (tmp_path / "report.json").write_text(json.dumps({"inputs": stamp, "asset_inputs": pins}), encoding="utf-8")
    paths = [tmp_path / "Current.esm"]
    calls, asset_calls = [], []

    def normalize(snapshot, source_paths):
        calls.append(source_paths)
        snapshot["refs"][case["tree"]].update(position=source_position, plugin="SourcePlacement.esp")
        return {"fixture-stale-output": True}

    def assets(instance, profile, current_paths):
        asset_calls.append(current_paths)
        return object()

    monkeypatch.setattr(tree_scene.audit, "release", lambda *args: paths)
    monkeypatch.setattr(tree_scene.audit, "source_placements", normalize)
    monkeypatch.setattr(tree_scene.audit, "Assets", assets)
    monkeypatch.setattr(tree_scene.audit, "Geometry", lambda *args: geometry)
    if changed_plugin:
        pinned_paths[0].write_bytes(b"changed source")
        with pytest.raises(ValueError):
            tree_scene.build_scenes(tmp_path, [case, second])
        assert calls == []
        assert asset_calls == []
        return
    outputs = tree_scene.build_scenes(tmp_path, [case, second])
    assert calls == [pinned_paths]
    assert asset_calls == [paths]
    for path in outputs.values():
        scene = json.loads(path.read_text(encoding="utf-8"))
        assert scene["origin"] == source_position
        assert scene["subject"]["placement_source"] == "SourcePlacement.esp"
        assert scene["subject"]["placement_winner"] == "DynDOLOD.esp"
