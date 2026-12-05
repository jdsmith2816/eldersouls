"""Exercise the staged Mutagen builder on an isolated synthetic exterior plugin."""
import json
from pathlib import Path
import struct
import subprocess

from landscape_records import records
from landscape_seams import ROOT


def sub(tag, body):
    return tag.encode()+struct.pack("<H", len(body))+body


def rec(tag, identity, body=b"", flags=0):
    return tag.encode()+struct.pack("<IIIHHHH", len(body), flags, identity, 0, 0, 44, 0)+body


def group(label, kind, children):
    body = b"".join(children)
    return b"GRUP"+struct.pack("<I", 24+len(body))+label+struct.pack("<iHHHH", kind, 0, 0, 0, 0)+body


def test_reviewed_disable_and_navcut_preserve_winning_records(tmp_path):
    source = tmp_path / "Fixture.esm"
    header = rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 7, 0x900)), 1)
    tree = rec("TREE", 0x803, sub("EDID", b"FixtureTree\0")+sub("OBND", struct.pack("<6h", -5, -5, 0, 5, 5, 100)))
    marker = rec("STAT", 0x21, sub("EDID", b"CollisionMarker\0"))
    world = rec("WRLD", 0x800, sub("EDID", b"FixtureWorld\0")+sub("DATA", b"\0"))
    cell = rec("CELL", 0x801, sub("DATA", b"\0\0")+sub("XCLC", struct.pack("<iiI", 0, 0, 0)))
    data = struct.pack("<6f", 128, 128, 200, 0, 0, .7)
    body = sub("NAME", struct.pack("<I", 0x803))+sub("XSCL", struct.pack("<f", 2))+sub("DATA", data)
    ref1 = rec("REFR", 0x802, body)
    ref2 = rec("REFR", 0x805, body)
    primitive = sub("NAME", struct.pack("<I", 0x21))+sub("XPRM", struct.pack("<7fI", 64, 64, 2048, 1, 0, 0, .3, 1))+sub("XTRI", struct.pack("<I", 49))+sub("DATA", data)
    template = rec("REFR", 0x804, primitive)
    cell_children = group(struct.pack("<I", 0x801), 6, [group(struct.pack("<I", 0x801), 9, [ref1, ref2, template])])
    children = group(struct.pack("<I", 0x800), 1, [group(struct.pack("<hh", 0, 0), 4, [group(struct.pack("<hh", 0, 0), 5, [cell, cell_children])])])
    source.write_bytes(header+group(b"TREE", 0, [tree])+group(b"STAT", 0, [marker])+group(b"WRLD", 0, [world, children]))
    first, second = "000802:Fixture.esm", "000805:Fixture.esm"
    reference = {"world": "000800:Fixture.esm", "cell": "000801:Fixture.esm", "plugin": "Fixture.esm", "position": [128, 128, 200], "rotation": [0, 0, .7], "scale": 2}
    plan = {"paths": [str(source)], "output": str(tmp_path / "staged"), "disables": [{"tree": first, "approved": True}],
            "navcuts": [{"tree": second, "approved": True, "trunk": {"radius": 5, "center": [0, 0]}, "margin_units": 16}],
            "navcutTemplate": "000804:Fixture.esm", "references": {first: reference, second: reference}}
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    subprocess.run(["dotnet", "run", "--project", str(ROOT / "tools/audit/TreePlacementPatch/TreePlacementPatch.csproj"), "--", str(plan_path)], check=True, capture_output=True)
    disabled = list(records(tmp_path / "staged/Elder Souls - Tree Placement.esp", {b"REFR"}))
    assert len(disabled) == 1
    output = disabled[0][0]
    assert output.flags & 0x800
    assert output.fid & 0xFFFFFF == 0x802
    assert output.get(b"DATA") == data
    assert output.get(b"XSCL") == struct.pack("<f", 2)
    boxes = list(records(tmp_path / "staged/Elder Souls - Tree Navcuts.esp", {b"REFR", b"NAVM"}))
    assert len(boxes) == 1
    cutter = boxes[0][0]
    assert cutter.type == "REFR"
    assert cutter.get(b"XTRI") == struct.pack("<I", 49)
    assert struct.unpack_from("<3f", cutter.get(b"XPRM")) == (26., 26., 2048.)
    assert cutter.get(b"DATA") == data
    assert not list(tmp_path.glob("*.bsa"))
    assert source.read_bytes().startswith(header)
