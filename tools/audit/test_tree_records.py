"""Winning-reference behavior, independent of a local MO2 installation."""
from pathlib import Path
import struct

import tree_clipping
from esp_edit import Record


def record(tag, identity, body=b"", flags=0):
    return Record(tag+struct.pack("<IIIHHHH", len(body), flags, identity, 0, 0, 44, 0)+body)


def sub(tag, data):
    return tag+struct.pack("<H", len(data))+data


def test_deleted_winner_does_not_retain_source_placement(monkeypatch):
    source = Path("Dark_Forests_FULL.esp")
    later = Path("Later.esp")
    header = record(b"TES4", 0)
    override_header = record(b"TES4", 0, sub(b"MAST", b"Dark_Forests_FULL.esp\0"))
    base = record(b"TREE", 0x803)
    placed = record(b"REFR", 0x802, sub(b"NAME", struct.pack("<I", 0x803))+sub(b"DATA", struct.pack("<6f", 100, 100, 0, 0, 0, 0)))
    deleted = record(b"REFR", 0x802, flags=0x20)

    def selected(path, wanted):
        rows = [header, base, placed] if path == source else [override_header, deleted]
        for row in rows:
            if row.type.encode() in wanted:
                yield row, 0x800, 0x801

    monkeypatch.setattr(tree_clipping, "records", selected)
    state = tree_clipping.scan([source, later])
    assert "000802:dark_forests_full.esp" in state["df_refs"]
    assert "000802:dark_forests_full.esp" not in state["refs"]


def test_bad_master_index_remains_explicit_not_a_guessed_form():
    assert tree_clipping.key(0x0500AA05, ["Skyrim.esm", "SMIM-SE-Merged-All.esp"]) == "unresolved-0500AA05:smim-se-merged-all.esp"
    assert tree_clipping.key(0x00000800, ["Skyrim.esm", "Fixture.esp"]) == "000800:skyrim.esm"


def test_localized_location_names_use_winning_strings(monkeypatch):
    table_bytes = b"Whiterun\0Whiterun outskirts\0"
    table = struct.pack("<IIIIII", 2, len(table_bytes), 77, 0, 88, 9)+table_bytes
    header = record(b"TES4", 0, flags=0x80)
    location = record(b"LCTN", 0x800, sub(b"EDID", b"WhiterunLocation\0")+sub(b"FULL", struct.pack("<I", 77)))
    cell = record(b"CELL", 0x801, sub(b"FULL", struct.pack("<I", 88)))

    def selected(path, wanted):
        for row in (header, location, cell):
            yield row, None, None

    class Assets:
        def asset(self, name):
            assert name == "strings/Skyrim_english.strings"
            return "winning archive", table

    monkeypatch.setattr(tree_clipping, "records", selected)
    state = {"locations": {}, "cells": {"000801:skyrim.esm": {}}, "worlds": {}}
    coverage = tree_clipping.resolve_names(state, Assets(), [Path("Skyrim.esm")])
    assert state["locations"]["000800:skyrim.esm"] == "Whiterun"
    assert state["cells"]["000801:skyrim.esm"]["name"] == "Whiterun outskirts"
    assert coverage["missing_string_tables"] == []


def test_build_output_inside_instance_is_refused(tmp_path):
    import subprocess
    import sys
    instance = tmp_path / "MO2"
    output = instance / "mods/ShouldNotExist"
    result = subprocess.run([sys.executable, str(Path(tree_clipping.__file__)), "build", "--instance", str(instance), "--out", str(output)],
                            capture_output=True, text=True)
    assert result.returncode == 2
    assert "outside the MO2 instance" in result.stderr
    assert not instance.exists()


def test_vanilla_origin_cleanup_matches_changed_master_order_without_DF_master(monkeypatch):
    source, later = Path("Dark_Forests_FULL.esp"), Path("Later.esp")
    first_header = record(b"TES4", 0, sub(b"MAST", b"Skyrim.esm\0")+sub(b"MAST", b"Update.esm\0"))
    last_header = record(b"TES4", 0, sub(b"MAST", b"Dawnguard.esm\0")+sub(b"MAST", b"Skyrim.esm\0"))
    original = record(b"REFR", 0x802, sub(b"NAME", struct.pack("<I", 0x803))+sub(b"DATA", struct.pack("<6f", 100, 100, 0, 0, 0, 0)))
    inactive = record(b"REFR", 0x01000802, flags=0x800)

    def selected(path, wanted):
        for row in ([first_header, original] if path == source else [last_header, inactive]):
            yield row, 0x800 if path == source else 0x01000800, 0x801 if path == source else 0x01000801

    monkeypatch.setattr(tree_clipping, "records", selected)
    identity = "000802:Skyrim.esm"
    state = {"df_refs": [identity], "df_original": {}, "refs": {identity: {"old": True}}, "bases": {}, "worlds": {}, "cells": {}}
    result = tree_clipping.winning_df_status([source, later], state)
    assert result["counts"] == {"initially disabled": 1}
    assert result["inactive_by_provider"] == {"Later.esp": 1}
    assert result["preserved_inactive"][0]["key"] == identity
    assert result["later_overrides_without_DF_master"][0]["winner"] == "Later.esp"
    assert identity not in state["refs"]


def test_global_tree_is_retained_when_base_appears_after_reference(monkeypatch):
    path = Path("Example.esp")
    header = record(b"TES4", 0)
    placed = record(b"REFR", 0x802, sub(b"NAME", struct.pack("<I", 0x803))+sub(b"DATA", struct.pack("<6f", 100, 100, 0, 0, 0, 0)))
    base = record(b"TREE", 0x803)

    def selected(path, wanted):
        for row in (header, placed, base):
            if row.type.encode() in wanted:
                yield row, 0x800, 0x801

    monkeypatch.setattr(tree_clipping, "records", selected)
    state = tree_clipping.scan([path])
    assert state["refs"]["000802:example.esp"]["base"] == "000803:example.esp"
    assert state["bases"]["000803:example.esp"]["kind"] == "TREE"
