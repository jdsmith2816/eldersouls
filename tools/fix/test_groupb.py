"""Byte preservation and destination contracts for the ordered Group B pass."""
import struct
import tomllib

import pytest

from tools.fix.rom.script_edits import normalized_header
import groupb


def record(tag, fid, value):
    body = b"EDID" + struct.pack("<H", len(value) + 1) + value + b"\0"
    return tag + struct.pack("<5I", len(body), 0, fid, 0, 44) + body


def plugin(path, owned=b"owned", unowned=b"unchanged"):
    master = b"Skyrim.esm\0"
    body = b"HEDR" + struct.pack("<HfII", 12, 1.7, 2, 0x800)
    body += b"MAST" + struct.pack("<H", len(master)) + master
    body += b"DATA" + struct.pack("<HQ", 8, 0)
    header = b"TES4" + struct.pack("<5I", len(body), 0, 0, 0, 44) + body
    path.write_bytes(header + record(b"WEAP", 0x100, owned) + record(b"WEAP", 0x101, unowned))


def test_preserves_unowned_bytes_and_retains_owned_changes(tmp_path):
    before, after = tmp_path / "before.esp", tmp_path / "after.esp"
    plugin(before)
    plugin(after, b"replacement", b"serializer changed this")
    owned = {("skyrim.esm", 0x100)}
    intended = groupb.records(after)[1][("skyrim.esm", 0x100)]
    groupb.preserve(before, after, owned)
    assert groupb.records(after)[1][("skyrim.esm", 0x100)] == intended
    assert groupb.records(after)[1][("skyrim.esm", 0x101)] == groupb.records(before)[1][("skyrim.esm", 0x101)]
    once = after.read_bytes()
    groupb.preserve(before, after, owned)
    assert after.read_bytes() == once


def test_install_targets_successors_and_existing_patch_mods(tmp_path):
    out = tmp_path / "out"
    for mod, rel in [(groupb.ROM, "optional/RoM - WMA Patch.esp"),
                     (groupb.BEAST, "meshes/head.nif"), (groupb.PATCHES, groupb.GP)]:
        path = out / mod / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"generated")
    targets = {target.relative_to(tmp_path / "lane").as_posix()
               for _, target in groupb.install_plan(tmp_path / "lane", out)}
    assert targets == {
        "mods/Reliquary of Myth - Artifact Overhaul (1.6.1170)/optional/RoM - WMA Patch.esp",
        "mods/Beast Hair Horn Beard and Brow (1.6.1170)/meshes/head.nif",
        "mods/Elder Souls - Patches/Elder Souls - General Patch.esp",
    }


def test_apply_refuses_open_machine_session(monkeypatch):
    monkeypatch.setattr(groupb, "running", lambda: [{"Name": "DynDOLODx64.exe", "ProcessId": 123}])
    with pytest.raises(ValueError, match="DynDOLOD"):
        groupb.closed()


def test_content_hashes_ignore_timestamps_but_detect_changes(tmp_path):
    path = tmp_path / "output.esp"
    path.write_bytes(b"first")
    before = groupb.hashes(tmp_path)
    path.touch()
    assert groupb.hashes(tmp_path) == before
    path.write_bytes(b"second")
    assert groupb.hashes(tmp_path) != before


def test_manifest_sources_replace_originals_without_optional_spid():
    manifest = tomllib.loads((groupb.ROOT / "tools/upgrade/manifest.toml").read_text())
    mods = {row["name"]: row for row in manifest["mod"]}
    for old in groupb.SOURCE_MODS:
        assert mods[old + " (1.6.1170)"]["replaces"] == [old]
    assert "files" not in mods["Serana Dialogue Add-On (1.6.1170)"]
    soundtrack = mods["Soulmancer Music Merge (1.6.1170)"]["files"]
    assert len(soundtrack) == 2
    assert not any("DISTR" in pattern for pattern in soundtrack)
    wintersun = mods["Wintersun - Serana Dialogue Add-On Patch (1.6.1170)"]["files"]
    assert wintersun["SDA Wintersun Patch.esp"] == "Wintersun - Faiths of Skyrim - SeranaDialogAddon Patch.esp"
    assert mods[groupb.BEAST + " (1.6.1170)"]["files"] == {"data/BeastHHBB.esp": "optional/BeastHHBB.esp"}


def test_pex_normalization_changes_only_header_provenance():
    source = b"Example.psc"
    body = b"\x00\x03body bytes and string indices stay unchanged"

    def compiled(time, user, machine):
        fields = b"".join(struct.pack(">H", len(value)) + value for value in (source, user, machine))
        return bytes.fromhex("fa57c0de03020001") + struct.pack(">Q", time) + fields + body

    first = normalized_header(compiled(100, b"first-user", b"first-machine"))
    assert first == normalized_header(compiled(200, b"another-user", b"another-machine"))
    assert first == bytes.fromhex("fa57c0de03020001") + bytes(8) + struct.pack(">H", len(source)) + source + bytes(4) + body
    assert normalized_header(first) == first
