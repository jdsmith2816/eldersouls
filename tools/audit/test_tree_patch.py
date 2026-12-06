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
    data = struct.pack("<6f", 128, 128, 200, .2, -.4, .7)
    body = sub("NAME", struct.pack("<I", 0x803))+sub("XSCL", struct.pack("<f", 2))+sub("DATA", data)
    ref1 = rec("REFR", 0x802, body)
    ref2 = rec("REFR", 0x805, body)
    primitive = sub("NAME", struct.pack("<I", 0x21))+sub("XPRM", struct.pack("<7fI", 64, 64, 2048, 1, 0, 0, .3, 1))+sub("XTRI", struct.pack("<I", 49))+sub("DATA", data)
    template = rec("REFR", 0x804, primitive)
    cell_children = group(struct.pack("<I", 0x801), 6, [group(struct.pack("<I", 0x801), 9, [ref1, ref2, template])])
    children = group(struct.pack("<I", 0x800), 1, [group(struct.pack("<hh", 0, 0), 4, [group(struct.pack("<hh", 0, 0), 5, [cell, cell_children])])])
    source.write_bytes(header+group(b"TREE", 0, [tree])+group(b"STAT", 0, [marker])+group(b"WRLD", 0, [world, children]))
    first, second = "000802:Fixture.esm", "000805:Fixture.esm"
    reference = {"world": "000800:Fixture.esm", "cell": "000801:Fixture.esm", "plugin": "Fixture.esm", "position": [128, 128, 200], "rotation": [.2, -.4, .7], "scale": 2}
    plan = {"paths": [str(source)], "output": str(tmp_path / "staged"), "disables": [{"tree": first, "approved": True}],
            "navcuts": [{"tree": second, "approved": True, "trunk": {"radius": 5, "center": [0, 0]}, "margin_units": 16, "center": [132, 135, 180]}],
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
    assert struct.unpack_from("<3f", cutter.get(b"XPRM")) == (26., 26., 128.)
    assert cutter.get(b"DATA") == struct.pack("<6f", 132, 135, 180, 0, 0, .7)
    assert not list(tmp_path.glob("*.bsa"))
    assert source.read_bytes().startswith(header)


def test_navcut_plan_uses_ground_height_for_a_tilted_tree(tmp_path, monkeypatch):
    import tree_clipping as clipping

    tree = "000805:Fixture.esm"
    world, cell = "000800:Fixture.esm", "000801:Fixture.esm"
    ref = {"world": world, "cell": cell, "plugin": "Fixture.esm", "position": [2048, 2048, 200],
           "rotation": [.2, -.4, .7], "scale": 2}
    state = {"refs": {tree: ref}, "worlds": {world: {}},
             "cells": {cell: {"key": cell, "world": world, "grid": [0, 0], "deleted": False}},
             "lands": {cell: {"heights": [45.0]*1089}},
             "primitive_examples": [{"key": "000804:Fixture.esm", "world": world, "layer": 49}]}
    row = {"tree": tree, "trunk": {"center": [3, -7], "radius": 5}, "margin_units": 16}
    monkeypatch.setattr(clipping.subprocess, "run", lambda *args, **kwargs: None)
    clipping.build_plan(None, state, {}, [], [], [row], tmp_path)
    plan = json.loads((tmp_path / "patch-plan.json").read_text())
    center = plan["navcuts"][0]["center"]
    assert center[:2] == clipping.transform([3, -7, 0], ref).tolist()[:2]
    assert center[2] == 45.0


def test_disable_safety_reads_winning_dependencies_and_scripts(tmp_path):
    source = tmp_path / "Safety.esm"
    header = rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 12, 0x900)), 1)
    tree = rec("TREE", 0x803, sub("EDID", b"SafetyTree\0"))
    world = rec("WRLD", 0x800, sub("EDID", b"SafetyWorld\0")+sub("DATA", b"\0"))
    cell = rec("CELL", 0x801, sub("DATA", b"\0\0")+sub("XCLC", struct.pack("<iiI", 0, 0, 0)))
    body = sub("NAME", struct.pack("<I", 0x803))+sub("DATA", struct.pack("<6f", 128, 128, 200, 0, 0, 0))
    script = b"SafetyScript"
    vmad = struct.pack("<HHHH", 5, 2, 1, len(script))+script+struct.pack("<BH", 0, 0)
    refs = [rec("REFR", 0x802, body), rec("REFR", 0x804, body, 0x400),
            rec("REFR", 0x805, body+sub("XESP", struct.pack("<II", 0x806, 0))),
            rec("REFR", 0x806, body), rec("REFR", 0x807, body+sub("VMAD", vmad))]
    cell_children = group(struct.pack("<I", 0x801), 6, [group(struct.pack("<I", 0x801), 9, refs)])
    children = group(struct.pack("<I", 0x800), 1, [group(struct.pack("<hh", 0, 0), 4, [
        group(struct.pack("<hh", 0, 0), 5, [cell, cell_children])])])
    unused_list = rec("FLST", 0x809, sub("EDID", b"UnusedTreeList\0")+sub("LNAM", struct.pack("<I", 0x802)))
    source.write_bytes(header+group(b"TREE", 0, [tree])+group(b"FLST", 0, [unused_list])+group(b"WRLD", 0, [world, children]))
    targets = [f"{identity:06X}:Safety.esm" for identity in (0x802, 0x804, 0x805, 0x806, 0x807)]
    request, response = tmp_path / "safety-request.json", tmp_path / "safety-response.json"
    request.write_text(json.dumps({"paths": [str(source)], "references": targets}), encoding="utf-8")
    subprocess.run(["dotnet", "run", "--project", str(ROOT / "tools/audit/TreePlacementPatch/TreePlacementPatch.csproj"),
                    "--", "disable-safety", str(request), str(response)], check=True, capture_output=True)
    reasons = json.loads(response.read_text(encoding="utf-8"))
    assert reasons[targets[0]] == []
    assert "persistent reference" in reasons[targets[1]]
    assert "has an enable parent" in reasons[targets[2]]
    assert "other objects depend on it" in reasons[targets[3]]
    assert "has scripts" in reasons[targets[4]]
    request.write_text(json.dumps({"paths": [str(source)], "references": targets,
        "externalReaders": {"000809:Safety.esm": ["scripts/runtime-reader.pex"]}}), encoding="utf-8")
    subprocess.run(["dotnet", "run", "--project", str(ROOT / "tools/audit/TreePlacementPatch/TreePlacementPatch.csproj"),
                    "--", "disable-safety", str(request), str(response)], check=True, capture_output=True)
    reasons = json.loads(response.read_text(encoding="utf-8"))
    assert "other objects depend on it" in reasons[targets[0]]
