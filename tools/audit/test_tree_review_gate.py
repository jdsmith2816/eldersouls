"""Scoped approval checks accept unrelated edits and reject changed review cells."""
import pytest
import struct

from test_tree_patch import group, rec, sub
from tree_review_gate import snapshot, validate

SCOPE = {"references": ["000802:Fixture.esm"], "cells": ["000801:Fixture.esm"],
         "worlds": ["000800:Fixture.esm"], "bases": ["000803:Fixture.esm"]}


def plugin(path, *, patch=False, extra=False, moved=False, other_cell=False):
    header = sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))
    if patch:
        header += sub("MAST", b"Fixture.esm\0") + sub("DATA", bytes(8))
    tree = rec("TREE", 0x803, sub("EDID", b"Tree\0"))
    world = rec("WRLD", 0x800, sub("EDID", b"World\0"))
    cell_id = 0x810 if other_cell else 0x801
    cell = rec("CELL", cell_id, sub("DATA", bytes(2)) + sub("XCLC", struct.pack("<iiI", 0, 0, 0)))
    placed = rec("REFR", 0x802, sub("NAME", struct.pack("<I", 0x803)) + sub("DATA", struct.pack("<6f", 999 if moved else 1, 2, 3, 0, 0, 0)), 0x800 if patch else 0)
    children = [placed]
    if extra:
        children.append(rec("REFR", 0x804, sub("NAME", struct.pack("<I", 0x803))))
    refs = group(struct.pack("<I", cell_id), 6, [group(struct.pack("<I", cell_id), 9, children)])
    blocks = group(struct.pack("<I", 0x800), 1, [group(bytes(4), 4, [group(bytes(4), 5, [cell, refs])])])
    path.write_bytes(rec("TES4", 0, header, 1) + group(b"TREE", 0, [tree]) + group(b"WRLD", 0, [world, blocks]))
    return path


def test_unrelated_plugin_changes_do_not_invalidate_review(tmp_path):
    source = plugin(tmp_path / "Fixture.esm")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE)}
    unrelated = tmp_path / "Death.esp"
    unrelated.write_bytes(rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))))
    assert validate([source, unrelated], review)["references"] == 1
    unrelated.write_bytes(unrelated.read_bytes() + group(b"BOOK", 0, [rec("BOOK", 0x900, sub("EDID", b"ChangedBook\0"))]))
    assert validate([source, unrelated], review)["references"] == 1


@pytest.mark.parametrize("name", ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"])
def test_generated_cell_override_does_not_change_source_snapshot(tmp_path, name):
    source = plugin(tmp_path / "Fixture.esm")
    baseline = snapshot([source], SCOPE)
    generated = tmp_path / name
    header = (sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))
              + sub("MAST", b"Fixture.esm\0") + sub("DATA", bytes(8)))
    cell = rec("CELL", 0x801, sub("DATA", bytes(2)) + sub("TVDT", b"new occlusion"))
    generated.write_bytes(rec("TES4", 0, header) + group(b"CELL", 0, [cell]))
    assert snapshot([source, generated], SCOPE) == baseline
    assert validate([source, generated], {"scope": SCOPE, "records": baseline})["references"] == 1


def test_changed_reference_or_added_cell_object_requires_review(tmp_path):
    source = plugin(tmp_path / "Fixture.esm")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE)}
    plugin(source, moved=True)
    with pytest.raises(ValueError):
        validate([source], review)
    plugin(source, extra=True)
    with pytest.raises(ValueError):
        validate([source], review)
    plugin(source, other_cell=True)
    with pytest.raises(ValueError):
        validate([source], review)


def test_installed_patch_must_contain_and_win_exact_disables(tmp_path):
    source = plugin(tmp_path / "Fixture.esm")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE)}
    patch = plugin(tmp_path / "Elder Souls - Tree Placement.esp", patch=True)
    assert validate([source, patch], review, SCOPE["references"], True)["installed_checked"]
    with pytest.raises(ValueError):
        validate([patch, source], review, SCOPE["references"], True)
    plugin(patch, patch=True, extra=True)
    with pytest.raises(ValueError):
        validate([source, patch], review, SCOPE["references"], True)


def test_patch_after_generated_output_is_rejected_even_when_it_wins(tmp_path):
    source = plugin(tmp_path / "Fixture.esm")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE)}
    patch = plugin(tmp_path / "Elder Souls - Tree Placement.esp", patch=True)
    generated = tmp_path / "DynDOLOD.esp"
    generated.write_bytes(rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))))
    assert validate([source, patch, generated], review, SCOPE["references"], True)["installed_checked"]
    with pytest.raises(ValueError):
        validate([source, generated, patch], review, SCOPE["references"], True)


def test_approval_outside_reviewed_scope_is_rejected(tmp_path):
    source = plugin(tmp_path / "Fixture.esm")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE)}
    with pytest.raises(ValueError):
        validate([source], review, ["000804:Fixture.esm"])


def test_reviewed_model_hash_is_rechecked(tmp_path):
    import hashlib
    from types import SimpleNamespace
    from tree_review_gate import model_path
    source = plugin(tmp_path / "Fixture.esm")
    name = model_path("Trees/Reviewed.NIF")
    assert name == "meshes\\trees\\reviewed.nif"
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE),
              "assets": {name: {"provider": "Trees", "sha256": hashlib.sha256(b"reviewed").hexdigest()}}}
    assets = SimpleNamespace(asset=lambda model: ("Trees", b"reviewed"))
    assert validate([source], review, assets=assets)["references"] == 1
    assets.asset = lambda model: ("Trees", b"changed")
    with pytest.raises(ValueError):
        validate([source], review, assets=assets)


def test_installed_patch_must_match_verified_bytes(tmp_path):
    import hashlib
    source = plugin(tmp_path / "Fixture.esm")
    patch = plugin(tmp_path / "Elder Souls - Tree Placement.esp", patch=True)
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE),
              "patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest()}
    assert validate([source, patch], review, SCOPE["references"], True)["installed_checked"]
    plugin(patch, patch=True, moved=True)
    with pytest.raises(ValueError):
        validate([source, patch], review, SCOPE["references"], True)


def test_scoped_build_survives_unrelated_stamp_changes_and_installed_patch(tmp_path, monkeypatch):
    import gzip
    import json
    from types import SimpleNamespace
    import tree_clipping as audit
    source = plugin(tmp_path / "Fixture.esm")
    patch = plugin(tmp_path / "Elder Souls - Tree Placement.esp", patch=True)
    navcut = navcut_fixture(tmp_path / "Elder Souls - Tree Navcuts.esp")
    paths = [source, patch, navcut]
    key = SCOPE["references"][0]
    out = tmp_path / "audit"
    out.mkdir()
    state = {"refs": {key: {"plugin": "Fixture.esm"}}, "df_refs": [key],
             "bases": {}, "cells": {}, "worlds": {}}
    with gzip.open(out / "record-snapshot.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(state, stream)
    for name, rows in (("disable", [{"tree": key}]), ("navcut", [])):
        (out / f"{name}-list.json").write_text(json.dumps({"inputs": {"old": True}, "references": rows}))
    overlay = {"schema": 3, "inputs": {"old": True}, "disable": [key], "navcut": [],
               "review_scope": {"scope": SCOPE, "records": snapshot([source], SCOPE)}}
    (out / "approvals.json").write_text(json.dumps(overlay))
    (out / "report.json").write_text(json.dumps({"findings": [{"tree": key}], "asset_inputs": {}}))
    monkeypatch.setattr(audit, "release", lambda instance, profile: paths)
    monkeypatch.setattr(audit, "fingerprint", lambda *args: {"new": True})

    def assets(instance, profile, mounted):
        assert mounted == paths
        return SimpleNamespace()

    def safety(state, source_paths, *args):
        assert source_paths == [source]
        return {key: ""}

    def stage(args, state, stamp, source_paths, disables, navcuts, output):
        (output / "result.json").write_text(json.dumps({
            "source_paths": [path.name for path in source_paths],
            "disables": [row["tree"] for row in disables], "navcuts": navcuts}))

    monkeypatch.setattr(audit, "Assets", assets)
    monkeypatch.setattr(audit, "disable_safety", safety)
    monkeypatch.setattr(audit, "build_plan", stage)
    audit.build(SimpleNamespace(out=out, instance=tmp_path, profile="Test"))
    assert json.loads((out / "result.json").read_text()) == {
        "source_paths": ["Fixture.esm"], "disables": [key], "navcuts": []}


def navcut_fixture(path, *, half_height=128, roll=0, layer=49, extra=False):
    header = sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))
    for master in (b"Skyrim.esm\0", b"Fixture.esm\0"):
        header += sub("MAST", master) + sub("DATA", bytes(8))
    body = (sub("NAME", struct.pack("<I", 0x21))
            + sub("XPRM", struct.pack("<7fI", 32, 32, half_height, 1, 0, 0, 0, 1))
            + sub("XTRI", struct.pack("<I", layer))
            + sub("DATA", struct.pack("<6f", 1, 2, 3, roll, 0, .7)))
    refs = [rec("REFR", 0x02000001, body)]
    if extra:
        refs.append(rec("REFR", 0x02000002, body))
    path.write_bytes(rec("TES4", 0, header) + group(b"REFR", 0, refs))
    return path


@pytest.mark.parametrize("bad", [
    {"half_height": 64}, {"roll": .2}, {"layer": 48}, {"extra": True},
])
def test_generated_navcuts_require_upright_ground_band_boxes(tmp_path, bad):
    import hashlib
    source = plugin(tmp_path / "Fixture.esm")
    placement = tmp_path / "Elder Souls - Tree Placement.esp"
    placement.write_bytes(rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))))
    box = navcut_fixture(tmp_path / "Elder Souls - Tree Navcuts.esp")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE),
              "navcut_patch": {"sha256": hashlib.sha256(box.read_bytes()).hexdigest(),
                               "references": {SCOPE["references"][0]: "000001:Elder Souls - Tree Navcuts.esp"}}}
    assert validate([source, placement, box], review, require_installed=True, navcuts=SCOPE["references"])["navcuts"] == 1
    navcut_fixture(box, **bad)
    review["navcut_patch"]["sha256"] = hashlib.sha256(box.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        validate([source, placement, box], review, require_installed=True, navcuts=SCOPE["references"])


def test_generated_navcut_must_win_and_match_approved_source_tree(tmp_path):
    import hashlib
    source = plugin(tmp_path / "Fixture.esm")
    placement = tmp_path / "Elder Souls - Tree Placement.esp"
    placement.write_bytes(rec("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900))))
    box = navcut_fixture(tmp_path / "Elder Souls - Tree Navcuts.esp")
    review = {"scope": SCOPE, "records": snapshot([source], SCOPE),
              "navcut_patch": {"sha256": hashlib.sha256(box.read_bytes()).hexdigest(),
                               "references": {SCOPE["references"][0]: "000001:Elder Souls - Tree Navcuts.esp"}}}
    later = tmp_path / "Later.esp"
    header = sub("HEDR", struct.pack("<fII", 1.7, 0, 0x900)) + sub("MAST", b"Elder Souls - Tree Navcuts.esp\0") + sub("DATA", bytes(8))
    later.write_bytes(rec("TES4", 0, header) + group(b"REFR", 0, [rec("REFR", 1, flags=0x800)]))
    with pytest.raises(ValueError):
        validate([source, placement, box, later], review, require_installed=True, navcuts=SCOPE["references"])
    with pytest.raises(ValueError):
        validate([source, placement, box], review, require_installed=True)
