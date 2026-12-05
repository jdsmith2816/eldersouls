"""Rebuild real LAND records and check normals on both sides of a changed edge."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import landscape_seams as seams
from landscape_records import HeightSnapshot, records
from test_landscape_seams import fixture_plugin, record, sub, group, snapshot, cell, land

sys.path.insert(0, str(seams.ROOT / "tools/fix"))
from landscape_plan import representable, propose
from esp_edit import Plugin


def setUpModule():
    (seams.ROOT / ".scratch/landscape-audit").mkdir(parents=True,exist_ok=True)
    subprocess.run(["dotnet", "build", str(seams.PROJECT), "--nologo", "-v", "quiet"], check=True, capture_output=True)


class NormalTests(unittest.TestCase):
    def test_partial_edge_regenerates_both_normal_stencils_without_moving_interiors(self):
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            folder = Path(temp)
            plugin, patch = folder / "Fixture.esp", folder / "Repair.esp"
            fixture_plugin(plugin, neighbour=True)
            original = Plugin(plugin)
            for record in original.records():
                if record.type != "LAND":
                    continue
                gradients = bytearray(1089)
                normals = bytearray(bytes([0, 0, 127])*1089)
                if record.fid == 0x802:
                    gradients[16*33+32] = 246
                    normals[(16*33+31)*3:(16*33+31)*3+3] = bytes([38, 0, 121])
                else:
                    normals[(16*33+1)*3:(16*33+1)*3+3] = bytes([218, 0, 121])
                record.set(b"VHGT", struct.pack("<f", 20)+gradients+bytes(3))
                if record.get(b"VNML") is None:
                    record.subs.append((b"VNML", bytes(normals)))
                    record.dirty = True
                else:
                    record.set(b"VNML", bytes(normals))
            original.save(plugin)
            plan = folder / "plan.json"
            plan.write_text(json.dumps({"paths":[str(plugin)], "regenerateNormals":True,
                "normalCells":["000801:Fixture.esp","000803:Fixture.esp"], "operations":[{
                    "mode":"edge", "world":"000800:Fixture.esp", "sourceCell":"000803:Fixture.esp",
                    "targetCell":"000801:Fixture.esp", "sourceEdge":"W", "targetEdge":"E", "vertices":[16]}]}))
            subprocess.run(["dotnet",str(seams.DLL),"--build-patch",str(plan),str(patch)],check=True,capture_output=True)
            before = HeightSnapshot().load_plugins([plugin])
            after = HeightSnapshot().load_plugins([plugin,patch])
            self.assertIn("000800:Fixture.esp|0,0|E|height",seams.audit(before))
            self.assertNotIn("000800:Fixture.esp|0,0|E|height",seams.audit(after))
            old, new = before.full["000802:Fixture.esp"],after.full["000802:Fixture.esp"]
            self.assertEqual([i for i,(a,b) in enumerate(zip(old,new)) if a != b],[16*33+32])
            repaired = {r.fid & 0xFFFFFF:r for r,_,_ in records(patch,{b"LAND"})}
            self.assertEqual(set(repaired),{0x802,0x804})
            for form,x in ((0x802,31),(0x804,1)):
                self.assertEqual(repaired[form].get(b"VNML")[(16*33+x)*3:(16*33+x)*3+3],bytes([0,0,127]))
            previous = next(r for r,_,_ in records(plugin,{b"LAND"}) if r.fid == 0x802)
            self.assertEqual([(t,d) for t,d in previous.subs if t not in (b"VHGT",b"VNML")],
                             [(t,d) for t,d in repaired[0x802].subs if t not in (b"VHGT",b"VNML")])

    def test_four_cell_corner_regenerates_every_duplicate_normal(self):
        with tempfile.TemporaryDirectory(dir=seams.ROOT / ".scratch/landscape-audit") as temp:
            folder = Path(temp)
            plugin,patch = folder / "CornerWorld.esp",folder / "CornerRepair.esp"
            header = record("TES4",0,sub("HEDR",struct.pack("<fII",1.7,9,0x1000)))
            world = record("WRLD",0x800,sub("EDID",b"CornerWorld\0")+sub("DATA",b"\0"))
            body = b""
            keys = []
            for i,(cx,cy) in enumerate(((0,0),(1,0),(0,1),(1,1))):
                cell_id = 0x801+i*2
                keys.append(f"{cell_id:06X}:CornerWorld.esp")
                c = record("CELL",cell_id,sub("DATA",bytes(2))+sub("XCLC",struct.pack("<iiI",cx,cy,0)))
                gradients = bytearray(1089)
                if cx == cy == 1:
                    gradients[0],gradients[1],gradients[33] = 1,255,255
                normals = bytearray(bytes([0,0,127])*1089)
                x,y = (32 if cx == 0 else 0),(32 if cy == 0 else 0)
                normals[(y*33+x)*3:(y*33+x)*3+3] = bytes([10,0,126])
                terrain = record("LAND",cell_id+1,sub("DATA",struct.pack("<I",3))
                    +sub("VHGT",struct.pack("<f",20)+gradients+bytes(3))+sub("VNML",normals))
                body += c+group(struct.pack("<I",cell_id),6,group(struct.pack("<I",cell_id),9,terrain))
            plugin.write_bytes(header+group(b"WRLD",0,world+group(struct.pack("<I",0x800),1,group(bytes(4),4,group(bytes(4),5,body)))))
            plan = folder / "plan.json"
            plan.write_text(json.dumps({"paths":[str(plugin)],"regenerateNormals":True,"normalCells":keys,"operations":[{
                "mode":"corner","world":"000800:CornerWorld.esp","sourceCell":keys[0],"targetCell":keys[3],
                "sourceEdge":"NE","targetEdge":"SW"}]}))
            subprocess.run(["dotnet",str(seams.DLL),"--build-patch",str(plan),str(patch)],check=True,capture_output=True)
            after = HeightSnapshot().load_plugins([plugin,patch])
            self.assertFalse(any(row["kind"] in ("height","corner") for row in seams.audit(after).values()))
            repaired = {r.fid & 0xFFFFFF:r for r,_,_ in records(patch,{b"LAND"})}
            self.assertEqual(set(repaired),{0x802,0x804,0x806,0x808})
            for i,(cx,cy) in enumerate(((0,0),(1,0),(0,1),(1,1))):
                x,y = (32 if cx == 0 else 0),(32 if cy == 0 else 0)
                self.assertEqual(repaired[0x802+i*2].get(b"VNML")[(y*33+x)*3:(y*33+x)*3+3],bytes([0,0,127]))

    def test_equal_cost_authorities_are_not_chosen_arbitrarily(self):
        a,b = land(),land(1)
        b["key"] = "001001:Skyrim.esm"
        state = snapshot(cell(0,0,a,"Area.esp"),cell(1,0,b,"Area.esp"))
        state.full = {a["key"]:[0.0]*1089,b["key"]:[8.0]*1089}
        state.plugins = []
        rows = {key:row for key,row in seams.audit(state).items() if row["kind"] == "height"}
        for row in rows.values():
            row.update(vanilla="absent",vanilla_gap=0,accessibility={"status":"reachable candidate"})
        plan = propose(state,rows)
        self.assertEqual(plan["operations"],[])
        self.assertEqual(len(plan["deferred"]),1)

    def test_signed_byte_limit_rejects_1032_unit_edge_without_interior_changes(self):
        values = [0.0]*1089
        values[16*33+32] = 1032
        self.assertFalse(representable(values))
        values[16*33+32] = 1016
        self.assertTrue(representable(values))


if __name__ == "__main__":
    unittest.main()
