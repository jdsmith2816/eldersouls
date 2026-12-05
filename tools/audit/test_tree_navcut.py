"""Native SSE NIF fixture. Downloads the pinned reader into scratch on first use."""
import hashlib

import numpy as np
import pytest

from landscape_seams import ROOT
from tree_geometry import Geometry
from tree_navcut import performance_rows, stage_model


class FixtureAssets:
    def __init__(self, path):
        self.path = path

    def asset(self, name):
        return "synthetic SSE fixture", self.path.read_bytes()


def create_sse_tree(geometry, source, moved_root=False):
    from pyn.pynifly import PynBufferTypes
    nif = geometry.reader()
    try:
        nif.initialize("SKYRIMSE", str(source), root_type="BSFadeNode", root_name="FixtureTree")
        if moved_root:
            xform = nif.root.transform
            xform.scale = 2
            for i, value in enumerate([100, 20, 30]):
                xform.translation[i] = value
            for i, row in enumerate([[0, -1, 0], [1, 0, 0], [0, 0, 1]]):
                for j, value in enumerate(row):
                    xform.rotation[i][j] = value
            nif.root.transform = xform
            nif.root.write_properties()
        vertices = [(-8, -8, -32), (8, -8, -32), (8, 8, -32), (-8, 8, -32), (-8, -8, 1200), (8, -8, 1200), (8, 8, 1200), (-8, 8, 1200)]
        triangles = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
        nif.createShapeFromData("Trunk", vertices, triangles, [(0, 0)]*8, [(0, 0, 1)]*8,
                                use_type=PynBufferTypes.BSTriShapeBufType, parent=nif.root)
        nif.save()
    finally:
        nif.close()


@pytest.mark.parametrize("moved_root", [False, True])
def test_sse_model_navcut_keeps_render_mesh_and_roundtrips_layer(tmp_path, moved_root):
    source = tmp_path / "tree.nif"
    geometry = Geometry(FixtureAssets(source), ROOT / ".scratch/clipping")
    create_sse_tree(geometry, source, moved_root)
    trunk = geometry.trunk("tree.nif")
    assert trunk["height"] == (2430 if moved_root else 1200)
    assert trunk["stem_inferred"] is False
    destination = tmp_path / "patched.nif"
    radius = 24 if moved_root else 12
    center = np.array([100., 20.]) if moved_root else np.array([0., 0.])
    result = stage_model(geometry, "tree.nif", destination, hashlib.sha256(source.read_bytes()).hexdigest(),
                         {"radius": radius, "center": center})
    assert result["game"] == "SKYRIMSE"
    assert result["navcut_layer"] == 49
    assert result["render_geometry_unchanged"] is True
    assert result["collision_target_valid"] is True
    assert result["block_order"] == sorted(result["block_order"])
    assert result["radius_units"] == radius+16
    assert result["vertical_extent_units"] == [-2048, 2048]
    assert result["input_sha256"] != result["output_sha256"]
    with geometry.reader(str(destination)) as reread:
        prism = reread.nodes["ES_NAVCUT_Trunk_00"].collision_object.body.shape
        assert reread.nodes["ES_NAVCUT_Trunk_00"].collision_object.body.properties.motionSystem == 5
        point = np.array([*center, 0])/69.99125
        assert np.isclose(min(abs(np.dot(plane[:3], point)+plane[3]) for plane in prism.normals[:6])*69.99125, radius+16)


def test_performance_plan_has_real_route_and_locally_common_base(tmp_path):
    source = tmp_path / "tree.nif"
    geometry = Geometry(FixtureAssets(source), ROOT / ".scratch/clipping")
    create_sse_tree(geometry, source)
    world, common, global_common = "000800:fixture.esm", "000900:fixture.esm", "000901:fixture.esm"
    refs = {}
    for i, position in enumerate([[400, 400, 0], [700, 800, 0], [1300, 700, 0]]+[[6000+5000*i, 400, 0] for i in range(10)]):
        identity = f"{0x1000+i:06X}:fixture.esm"
        refs[identity] = {"key": identity, "base": common if i < 3 else global_common, "world": world, "position": position,
                          "rotation": [0, 0, 0], "scale": 1, "flags": 0}
    mesh = {"key": "000802:fixture.esm", "world": world, "grid": [0, 0], "plugin": "Fixture.esm", "vertices":
            [[0, 0, 0], [4096, 0, 0], [4096, 4096, 0], [0, 4096, 0]],
            "triangles": [[0, 1, 2, -1, -1, 1, 0, 0], [0, 2, 3, 0, -1, -1, 0, 0]]}
    state = {"df_refs": list(refs), "refs": refs, "bases": {k: {"kind": "TREE", "model": "tree.nif"} for k in (common, global_common)},
             "nav": {mesh["key"]: mesh}}
    plan = performance_rows(state, [{"base": global_common, "winning_instances": 10}, {"base": common, "winning_instances": 3}], geometry)
    assert plan["common_base"] == common
    assert plan["common_base_global_instances"] == 3
    assert plan["route"]["triangles"][0] != plan["route"]["triangles"][-1]
    assert plan["route"]["spawn_position"][:2] != plan["route"]["goal_position"][:2]
    assert len(plan["box_layout_first_N"]) == 200
    assert sum(not row["synthetic_stress_box"] for row in plan["box_layout_first_N"]) == 3
    assert [row["box_count"] for row in plan["rows"]] == [0, 50, 200, None, None]
