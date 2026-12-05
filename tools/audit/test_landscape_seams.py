"""Synthetic LAND fixtures exercise decoding, winners, attribution and report semantics."""
import base64
import gzip
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import landscape_seams as seams


def setUpModule():
    (seams.ROOT / ".scratch/landscape-audit").mkdir(parents=True, exist_ok=True)
    subprocess.run(["dotnet", "build", str(seams.PROJECT), "--nologo", "-v", "quiet"], check=True, capture_output=True)


def world():
    return {"kind": "world", "key": "00003C:Skyrim.esm", "edid": "Tamriel", "deleted": False, "parentFlags": None}


def land(offset=0, gradients=None, layers=None):
    return {"key": "001000:Skyrim.esm", "deleted": False, "flags": "Layers",
            "offset": offset, "gradients": base64.b64encode(gradients or bytes(1089)).decode(),
            "normals": base64.b64encode(bytes([0, 0, 127]) * 1089).decode(),
            "colors": base64.b64encode(bytes([255, 255, 255]) * 1089).decode(), "layers": layers or []}


def cell(x, y, data, plugin="Skyrim.esm", key=None):
    return {"kind": "cell", "world": "00003C:Skyrim.esm", "key": key or f"{100 + y * 10 + x:06X}:Skyrim.esm",
            "x": x, "y": y, "land": data, "plugin": plugin, "deleted": False, "location": "Null"}


def base(q, texture):
    return {"quadrant": q, "texture": texture, "alpha": False, "number": 0, "values": None}


def alpha(q, texture, number, pairs):
    return {"quadrant": q, "texture": texture, "alpha": True, "number": number,
            "values": [{"position": p, "opacity": a} for p, a in pairs]}


def snapshot(*rows):
    result = seams.Snapshot()
    result.consume(world())
    for row in rows:
        result.consume(row)
    return result


def sub(name, value):
    return name.encode() + struct.pack("<H", len(value)) + value


def record(name, form, value):
    return name.encode() + struct.pack("<IIIIHH", len(value), 0, form, 0, 44, 0) + value


def group(label, kind, value):
    return b"GRUP" + struct.pack("<I", len(value) + 24) + label + struct.pack("<iHHHH", kind, 0, 0, 0, 0) + value


def fixture_plugin(path, neighbour=False):
    """An asymmetric binary LAND proves the Mutagen row/column mapping too."""
    gradients = bytearray(1089)
    gradients[0], gradients[1], gradients[33], gradients[34] = 1, 2, 255, 3
    header = record("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 3, 0x1000)))
    wrld = record("WRLD", 0x800, sub("EDID", b"FixtureWorld\0") + sub("DATA", b"\0"))
    cell_record = record("CELL", 0x801, sub("DATA", struct.pack("<H", 0)) + sub("XCLC", struct.pack("<iiI", 0, 0, 0)))
    terrain = record("LAND", 0x802, sub("DATA", struct.pack("<I", 7))
                     + sub("VNML", bytes([0, 0, 127]) * 1089)
                     + sub("VHGT", struct.pack("<f", 10) + gradients + bytes(3))
                     + sub("VCLR", bytes([200, 100, 50]) * 1089)
                     + sub("BTXT", struct.pack("<IBBH", 0, 0, 0, 0))
                     + sub("ATXT", struct.pack("<IBBH", 0, 0, 0, 0))
                     + sub("VTXT", struct.pack("<HHf", 16, 0, .5)))
    child = group(struct.pack("<I", 0x801), 6, group(struct.pack("<I", 0x801), 9, terrain))
    extra = b""
    if neighbour:
        adjacent = record("CELL", 0x803, sub("DATA", struct.pack("<H", 0)) + sub("XCLC", struct.pack("<iiI", 1, 0, 0)))
        adjacent_land = record("LAND", 0x804, sub("DATA", struct.pack("<I", 1))
                               + sub("VHGT", struct.pack("<f", 20) + bytes(1092)))
        extra = adjacent + group(struct.pack("<I", 0x803), 6, group(struct.pack("<I", 0x803), 9, adjacent_land))
    block = group(bytes(4), 4, group(bytes(4), 5, cell_record + child + extra))
    path.write_bytes(header + group(b"WRLD", 0, wrld + group(struct.pack("<I", 0x800), 1, block)))


class LandscapeTests(unittest.TestCase):
    def test_signed_height_anchor_and_row_reset(self):
        gradients = bytearray(1089)
        gradients[0], gradients[1], gradients[33], gradients[34] = 1, 2, 255, 3
        heights = seams.decode_vhgt(10, gradients)
        self.assertEqual([heights[i] for i in (0, 1, 32, 33, 34, 65, 66)], [88, 104, 104, 80, 104, 104, 80])

    def test_height_gap_game_units_and_both_axes(self):
        s = snapshot(cell(0, 0, land()), cell(1, 0, land(2), "Area.esp"), cell(0, 1, land(-1)))
        findings = seams.audit(s)
        east = findings["00003C:Skyrim.esm|0,0|E|height"]
        north = findings["00003C:Skyrim.esm|0,0|N|height"]
        self.assertEqual(east["max_height_difference"], 16)
        self.assertEqual(north["max_height_difference"], 8)
        self.assertEqual(east["vertices"], list(range(33)))
        self.assertEqual(east["b"]["boundary_last_changed_by"], "Area.esp")

    def test_identical_cell_forward_does_not_erase_land(self):
        s = snapshot(cell(0, 0, land()), cell(1, 0, land(1), "Owner.esp"),
                     cell(1, 0, None, "CellOnly.esp"), cell(1, 0, land(1), "Forward.esp"))
        row = seams.audit(s)["00003C:Skyrim.esm|0,0|E|height"]
        self.assertEqual(row["b"]["winner"], "Forward.esp")
        self.assertEqual(row["b"]["boundary_last_changed_by"], "Owner.esp")

    def test_missing_land_and_missing_vhgt(self):
        missing = land()
        missing["gradients"] = missing["offset"] = None
        s = snapshot(cell(0, 0, land()), cell(1, 0, None), cell(0, 1, missing))
        self.assertEqual(CounterKinds(seams.audit(s))["missing_height"], 2)

    def test_diagonal_only_corner(self):
        s = snapshot(cell(0, 0, land()), cell(1, 1, land(4)))
        row = seams.audit(s)["00003C:Skyrim.esm|0,0|NE|corner"]
        self.assertEqual(row["max_height_difference"], 32)

    def test_normals_and_vertex_colors(self):
        b = land()
        b["normals"] = base64.b64encode(bytes([127, 0, 0]) * 1089).decode()
        b["colors"] = base64.b64encode(bytes([250, 255, 255]) * 1089).decode()
        findings = seams.audit(snapshot(cell(0, 0, land()), cell(1, 0, b)))
        self.assertEqual(findings["00003C:Skyrim.esm|0,0|E|normal"]["max_angle_degrees"], 90)
        self.assertEqual(findings["00003C:Skyrim.esm|0,0|E|color"]["max_channel_difference"], 5)

    def test_blend_residual_duplicates_and_normalization(self):
        layers = [base(0, "Dirt"), alpha(0, "Grass", 0, [(16, .25)]), alpha(0, "Grass", 1, [(16, .5)])]
        self.assertEqual(dict(seams.texture_grid(layers)[0, 16]), {"Dirt": .25, "Grass": .75})
        layers.append(alpha(0, "Stone", 2, [(16, .75)]))
        self.assertEqual(dict(seams.texture_grid(layers)[0, 16]), {"Grass": .5, "Stone": .5})
        self.assertEqual(dict(seams.texture_grid([])[2, 0]), {seams.DEFAULT: 1})

    def test_internal_and_cell_quadrant_seams(self):
        left = land(layers=[base(0, "Dirt"), base(1, "Grass"), base(2, "Dirt"), base(3, "Grass")])
        right = land(layers=[base(q, "Dirt") for q in range(4)])
        rows = seams.audit(snapshot(cell(0, 0, left), cell(1, 0, right)))
        textures = [r for r in rows.values() if r["kind"] == "texture"]
        self.assertEqual({r["edge"] for r in textures}, {"internal:q0-q1", "internal:q2-q3", "E:q1-q0", "E:q3-q2"})
        self.assertTrue(all(r["max_weight_difference"] == 1 for r in textures))

    def test_shared_quadrant_vertex_position_and_threshold(self):
        a = tuple((("Dirt", 1.0),) for _ in range(17))
        b = list(a)
        b[16] = (("Dirt", .7), ("Grass", .3))
        row = seams.compare_textures(a, b, {}, .15)
        self.assertEqual(row["vertices"], [16])
        self.assertIsNone(seams.compare_textures(a, b, {}, .31))

    def test_texture_aliases_do_not_create_false_seams(self):
        self.assertIsNone(seams.compare_textures([(("A", 1),)], [(("B", 1),)], {"A": "same.dds", "B": "same.dds"}, .15))

    def test_new_inherited_and_fixed(self):
        original = seams.audit(snapshot(cell(0, 0, land()), cell(1, 0, land(1))))
        current = seams.audit(snapshot(cell(0, 0, land()), cell(1, 0, land(2)), cell(0, 1, land(1))))
        fixed = seams.classify(current, original, {}, {})
        self.assertEqual(current["00003C:Skyrim.esm|0,0|E|height"]["relative_to_1_5_3"], "inherited")
        self.assertEqual(current["00003C:Skyrim.esm|0,0|N|height"]["relative_to_1_5_3"], "new")
        self.assertEqual(fixed, [])
        fixed = seams.classify({}, original, {}, {})
        self.assertEqual(fixed[0]["relative_to_1_5_3"], "fixed")

    def test_persistent_world_cell_is_not_a_terrain_cell(self):
        persistent = cell(0, 0, None, key="000D74:Skyrim.esm")
        persistent["topCell"] = True
        s = snapshot(persistent, cell(0, 0, land()), cell(1, 0, land(1)))
        self.assertEqual(CounterKinds(seams.audit(s))["height"], 1)

    def test_child_world_uses_parent_land(self):
        s = snapshot(cell(0, 0, land()), cell(1, 0, land(1)))
        s.consume({**world(), "key": "001111:Skyrim.esm", "edid": "Child",
                   "parent": world()["key"], "parentFlags": "UseLandData"})
        for x in (0, 1):
            child = cell(x, 0, None, key=f"00A00{x}:Skyrim.esm")
            child["world"] = "001111:Skyrim.esm"
            s.consume(child)
        row = seams.audit(s)["001111:Skyrim.esm|0,0|E|height"]
        self.assertEqual(row["max_height_difference"], 8)
        self.assertEqual(row["a"]["terrain_world"], world()["key"])

    def test_deleted_land_names_the_deleting_plugin(self):
        deleted = land()
        deleted["deleted"] = True
        s = snapshot(cell(0, 0, land()), cell(1, 0, land()),
                     cell(1, 0, deleted, "Delete.esp"))
        row = seams.audit(s)["00003C:Skyrim.esm|0,0|E|missing_height"]
        self.assertEqual(row["b"]["boundary_last_changed_by"], "Delete.esp")

    def test_no_landscape_world_does_not_claim_visible_tears(self):
        s = snapshot(cell(0, 0, land()), cell(1, 0, land(1)))
        s.worlds[world()["key"]]["flags"] = "NoLandscape"
        self.assertEqual(seams.audit(s), {})

    def test_vanilla_seam_changed_by_override_is_not_unchanged(self):
        vanilla = seams.audit(snapshot(cell(0, 0, land()), cell(1, 0, land(1))))
        current = seams.audit(snapshot(cell(0, 0, land()), cell(1, 0, land(2))))
        seams.classify(current, vanilla, vanilla, vanilla)
        row = current["00003C:Skyrim.esm|0,0|E|height"]
        self.assertEqual(row["vanilla"], "modified vanilla seam")
        self.assertTrue(row["changed_from_1_5_3"])

    def test_new_child_coverage_does_not_make_parent_seam_a_regression(self):
        old = seams.audit(snapshot(cell(0, 0, land()), cell(1, 0, land(1))))
        current = snapshot(cell(0, 0, land()), cell(1, 0, land(1)))
        current.consume({**world(), "key": "001111:Skyrim.esm", "edid": "Child",
                         "parent": world()["key"], "parentFlags": "UseLandData"})
        for x in (0, 1):
            child = cell(x, 0, None, key=f"00A00{x}:Skyrim.esm")
            child["world"] = "001111:Skyrim.esm"
            current.consume(child)
        findings = seams.audit(current)
        self.assertEqual(seams.classify(findings, old, old, old), [])
        row = findings["001111:Skyrim.esm|0,0|E|height"]
        self.assertEqual(row["relative_to_1_5_3"], "inherited")
        self.assertEqual(row["vanilla"], "vanilla seam unchanged")
        self.assertEqual(row["b"]["terrain_cell_key"], "000065:Skyrim.esm")

    def test_material_forward_preserves_the_texture_author(self):
        s = snapshot()
        s.consume({"kind": "txst", "key": "TX", "diffuse": "dirt.dds", "normal": "dirt_n.dds", "edid": "DirtSet", "plugin": "Owner.esp"})
        s.consume({"kind": "txst", "key": "TX", "diffuse": "dirt.dds", "normal": "dirt_n.dds", "edid": "DirtSet", "plugin": "Forward.esp"})
        s.consume({"kind": "ltex", "key": "LT", "txst": "TX", "edid": "LDirt", "plugin": "Skyrim.esm"})
        _, details = s.palette()
        self.assertEqual(details["LT"]["txst_plugin"], "Forward.esp")
        self.assertEqual(details["LT"]["txst_paths_last_changed_by"], "Owner.esp")

    def test_new_gap_detects_stale_heights_against_changed_official_edge(self):
        current = seams.audit(snapshot(cell(0, 0, land(), "Forest.esp"), cell(1, 0, land(8))))
        seams.classify(current, {}, {}, {})
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            exports = {}
            for label, offset in (("original", 0), ("vanilla-classic", 8)):
                path = Path(temp) / (label + ".jsonl.gz")
                exports[label] = path
                with gzip.open(path, "wt") as stream:
                    for x in (0, 1):
                        stream.write(json.dumps(cell(x, 0, land(offset))) + "\n")
            seams.explain_new_heights(current, exports)
        row = current["00003C:Skyrim.esm|0,0|E|height"]
        self.assertEqual(row["stale_height_side"], "a")
        self.assertEqual(row["height_version_evidence"]["vanilla-classic"][0]["heights"], [64] * 33)
        self.assertIn("Forest.esp", row["regression_explanation"])

    def test_mutagen_reads_binary_land_fixture(self):
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            folder = Path(temp)
            plugin = folder / "Fixture.esp"
            fixture_plugin(plugin)
            plan, output = folder / "plan.json", folder / "out.jsonl.gz"
            plan.write_text(json.dumps([str(plugin)]))
            subprocess.run(["dotnet", str(seams.DLL), str(plan), str(output)], check=True, capture_output=True)
            with gzip.open(output, "rt") as stream:
                rows = [json.loads(line) for line in stream]
            data = next(r for r in rows if r["kind"] == "cell")["land"]
            heights = seams.decode_vhgt(data["offset"], base64.b64decode(data["gradients"]))
            self.assertEqual([heights[i] for i in (0, 1, 33, 34)], [88, 104, 80, 104])
            self.assertEqual(data["layers"][1]["values"], [{"position": 16, "opacity": .5}])


class PatchTests(unittest.TestCase):
    def test_staged_edge_patch_roundtrips_and_closes_fixture_gap(self):
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            folder = Path(temp)
            plugin, patch = folder / "Fixture.esp", folder / "Proposed.esp"
            fixture_plugin(plugin, neighbour=True)
            plan = folder / "patch.json"
            plan.write_text(json.dumps({"paths": [str(plugin)], "operations": [{
                "mode": "edge", "world": "000800:Fixture.esp", "targetCell": "000803:Fixture.esp",
                "sourceCell": "000801:Fixture.esp", "targetEdge": "W", "sourceEdge": "E"}]}))
            subprocess.run(["dotnet", str(seams.DLL), "--build-patch", str(plan), str(patch)], check=True, capture_output=True)
            first = patch.read_bytes()
            subprocess.run(["dotnet", str(seams.DLL), "--build-patch", str(plan), str(patch)], check=True, capture_output=True)
            self.assertEqual(patch.read_bytes(), first, "Rebuilding the same plan must reproduce the plugin bytes")
            self.assertTrue(struct.unpack_from("<I", first, 8)[0] & 0x200, "The staged override must be ESL flagged")
            export_plan, output = folder / "export.json", folder / "out.jsonl.gz"
            export_plan.write_text(json.dumps([str(plugin), str(patch)]))
            subprocess.run(["dotnet", str(seams.DLL), str(export_plan), str(output)], check=True, capture_output=True)
            state = seams.Snapshot.load(output)
            self.assertNotIn("000800:Fixture.esp|0,0|E|height", seams.audit(state))
            with gzip.open(output, "rt") as stream:
                patch_rows = [r for line in stream if (r := json.loads(line)).get("plugin") == "Proposed.esp" and r["kind"] == "cell"]
            self.assertEqual(len(patch_rows), 1)
            self.assertEqual(patch_rows[0]["land"]["key"], "000804:Fixture.esp")

    def test_corner_patch_changes_only_the_shared_vertex(self):
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            folder = Path(temp)
            plugin, patch = folder / "Fixture.esp", folder / "Corner.esp"
            fixture_plugin(plugin, neighbour=True)
            plan = folder / "corner.json"
            plan.write_text(json.dumps({"paths": [str(plugin)], "operations": [{
                "mode": "corner", "world": "000800:Fixture.esp", "targetCell": "000803:Fixture.esp",
                "sourceCell": "000801:Fixture.esp", "targetEdge": "NW", "sourceEdge": "NE"}]}))
            subprocess.run(["dotnet", str(seams.DLL), "--build-patch", str(plan), str(patch)], check=True, capture_output=True)
            export_plan, output = folder / "export.json", folder / "out.jsonl.gz"
            export_plan.write_text(json.dumps([str(plugin), str(patch)]))
            subprocess.run(["dotnet", str(seams.DLL), str(export_plan), str(output)], check=True, capture_output=True)
            with gzip.open(output, "rt") as stream:
                rows = [r for line in stream if (r := json.loads(line))["kind"] == "cell" and r.get("land")]
            decode = lambda r: seams.decode_vhgt(r["land"]["offset"], base64.b64decode(r["land"]["gradients"]))
            previous = decode(next(r for r in rows if r["key"] == "000803:Fixture.esp" and r["plugin"] == "Fixture.esp"))
            current = decode(next(r for r in rows if r["plugin"] == "Corner.esp"))
            source = decode(next(r for r in rows if r["key"] == "000801:Fixture.esp"))
            self.assertEqual([i for i, (a, b) in enumerate(zip(previous, current)) if a != b], [32 * 33])
            self.assertEqual(current[32 * 33], source[-1])

    def test_nonadjacent_edge_plan_refuses_to_write_plugin(self):
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            folder = Path(temp)
            plugin, patch = folder / "Fixture.esp", folder / "Rejected.esp"
            fixture_plugin(plugin, neighbour=True)
            plan = folder / "invalid.json"
            plan.write_text(json.dumps({"paths": [str(plugin)], "operations": [{
                "mode": "edge", "world": "000800:Fixture.esp", "targetCell": "000803:Fixture.esp",
                "sourceCell": "000801:Fixture.esp", "targetEdge": "E", "sourceEdge": "E"}]}))
            result = subprocess.run(["dotnet", str(seams.DLL), "--build-patch", str(plan), str(patch)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(patch.exists())

    def test_exporter_refuses_outputs_outside_scratch(self):
        result = subprocess.run(["dotnet", str(seams.DLL), "unused.json", str(seams.ROOT / "MO2/never-created.gz")], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((seams.ROOT / "MO2/never-created.gz").exists())


def CounterKinds(rows):
    from collections import Counter
    return Counter(r["kind"] for r in rows.values())


if __name__ == "__main__":
    unittest.main()
