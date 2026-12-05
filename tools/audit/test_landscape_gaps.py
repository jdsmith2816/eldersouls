"""Terrain counts, exclusions and overlay failures from observable record data."""
from pathlib import Path
import struct
import tempfile
import unittest

import landscape_gaps as gaps
import landscape_seams as seams
from landscape_records import HeightSnapshot, accessibility, point_in_polygon
from test_landscape_seams import fixture_plugin, snapshot, cell, land


def setUpModule():
    (seams.ROOT / ".scratch/landscape-audit").mkdir(parents=True,exist_ok=True)


class GapTests(unittest.TestCase):
    def test_raw_reader_preserves_signed_grid_and_row_column_order(self):
        from esp_edit import Plugin
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            path = Path(temp) / "Fixture.esp"
            fixture_plugin(path, neighbour=True)
            plugin = Plugin(path)
            for record in plugin.records():
                if record.type == "CELL":
                    x, y, flags = struct.unpack("<iiI", record.get(b"XCLC"))
                    record.set(b"XCLC", struct.pack("<iiI", x-26, y-9, flags))
            plugin.save(path)
            state = HeightSnapshot().load_plugins([path])
            result = seams.audit(state)["000800:Fixture.esp|-26,-9|E|height"]
            self.assertEqual(result["a"]["cell"], [-26, -9])
            self.assertEqual(result["b"]["cell"], [-25, -9])
            self.assertEqual(result["heights_a"][:3], (104, 104, 80))
            self.assertEqual(result["heights_b"][:3], (160, 160, 160))
            self.assertEqual(result["max_height_difference"], 80)

    def test_water_default_sentinel_does_not_hide_above_water_edge(self):
        state = snapshot(cell(0, 0, land()), cell(1, 0, land(1)))
        state.regions = {}
        state.worlds["00003C:Skyrim.esm"]["defaultWater"] = -100
        for current in state.cells.values():
            current.record.update(hasWater=True, waterHeight=3.4028234663852886e38)
        row = seams.audit(state)["00003C:Skyrim.esm|0,0|E|height"]
        self.assertEqual(accessibility(row, state)["status"], "reachable candidate")
        state.worlds["00003C:Skyrim.esm"]["defaultWater"] = 100
        self.assertEqual(accessibility(row, state)["status"], "unreachable")
        self.assertEqual(accessibility(row, state)["sample_states"], {"underwater": 33, "reachable candidate": 0})

    def test_border_checks_every_gap_sample_and_includes_polygon_boundary(self):
        state = snapshot(cell(0, 0, land()), cell(1, 0, land(1)))
        state.regions = {"border": {"world": "00003C:Skyrim.esm", "border": True, "deleted": False,
            "polygons": [[(0, 0), (4096, 0), (4096, 2048), (0, 2048)]]}}
        row = seams.audit(state)["00003C:Skyrim.esm|0,0|E|height"]
        result = accessibility(row, state)
        self.assertEqual(result["sample_states"], {"reachable candidate": 17, "outside border": 16})
        self.assertEqual(result["status"], "reachable candidate")
        self.assertTrue(point_in_polygon(4096, 2048, state.regions["border"]["polygons"][0]))

    def test_distribution_assigns_boundaries_once(self):
        values = [1, 2, 7.5, 8, 31, 32, 128, 128.5]
        self.assertEqual(gaps.distribution([{"max_height_difference": n} for n in values]),
                         {"under 2": 1, "2 to under 8": 2, "8 to under 32": 2, "32 through 128": 2, "over 128": 1})

    def test_overlay_rejects_new_worse_and_unresolved_findings(self):
        before = {"height": {"kind":"height","max_height_difference": 64}, "normal": {"kind":"normal","max_angle_degrees": 1}}
        self.assertTrue(gaps.overlay_check(before, {"normal": before["normal"]}, ["height"])["passed"])
        self.assertFalse(gaps.overlay_check(before, {**before, "new": {"kind":"normal"}}, ["height"])["passed"])
        self.assertFalse(gaps.overlay_check(before, {"normal": {"kind":"normal","max_angle_degrees": 2}}, ["height"])["passed"])
        self.assertFalse(gaps.overlay_check(before, before, ["height"])["passed"])
        self.assertFalse(gaps.overlay_check({},{"retained-normal":{"kind":"normal","max_angle_degrees":1.87}},[])["passed"])

    def test_screenshot_plan_ranks_ten_biggest_with_fixed_absolute_pose(self):
        state = snapshot(cell(0, 0, land()), cell(1, 0, land(1)))
        row = seams.audit(state)["00003C:Skyrim.esm|0,0|E|height"]
        rows = [{**row,"id":str(i),"max_height_difference":i,"heights_a":[8-i]*33,"heights_b":[8]*33,
                 "accessibility":{"samples":[{"sample":0,"state":"reachable candidate"}]}} for i in range(12)]
        plan = gaps.screenshot_plan(rows)
        self.assertEqual([v["gap_units"] for v in plan["views"]], list(range(11, 1, -1)))
        self.assertEqual(plan["views"][0]["position"], [4096, 0, 8])

    def test_screenshot_target_is_reachable_and_actually_changed(self):
        state = snapshot(cell(0,0,land()),cell(1,0,land(1)))
        row = seams.audit(state)["00003C:Skyrim.esm|0,0|E|height"]
        row.update(heights_a=[-256]+[0]*32,heights_b=[-128,16,8]+[0]*30,
                   max_height_difference=128,worst_sample=0,
                   accessibility={"samples":[{"sample":0,"state":"underwater"},
                                             {"sample":1,"state":"reachable candidate"},
                                             {"sample":2,"state":"reachable candidate"}]})
        candidate = gaps.screenshot_plan([row])["views"][0]
        self.assertEqual((candidate["sample"],candidate["gap_units"]),(1,16))
        after_b = list(row["heights_b"])
        after_b[2] = 0
        repaired = gaps.screenshot_plan([row],{row["id"]:(row["heights_a"],after_b)})["views"][0]
        self.assertEqual((repaired["sample"],repaired["gap_units"],repaired["position"]),(2,8,[4096,256,8]))
        with self.assertRaisesRegex(ValueError,"No changed reachable screenshot sample"):
            gaps.screenshot_plan([row],{row["id"]:(row["heights_a"],row["heights_b"])})


if __name__ == "__main__":
    unittest.main()
