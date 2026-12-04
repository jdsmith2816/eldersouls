"""Byte preservation and destination contracts for the ordered Group B pass."""
import json
import re
import subprocess
import struct
import tomllib
import zipfile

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


def test_originals_survive_selected_lane_rename(tmp_path):
    lane, work = tmp_path / "old-lane", tmp_path / "work"
    profiles = lane / groupb.PROFILE
    profiles.mkdir(parents=True)
    for name in ("modlist.txt", "plugins.txt", "loadorder.txt"):
        (profiles / name).write_text("")
    source = lane / "mods/Serana Dialogue Add-On/SeranaDialogAddon.esp"
    source.parent.mkdir(parents=True)
    plugin(source)
    mutable = lane / "mods" / groupb.PATCHES
    (mutable / "optional").mkdir(parents=True)
    plugin(mutable / "optional/optional.esp")
    view = groupb.originals(lane, work)
    expected = json.loads((view / "inputs.json").read_text())
    moved = lane.rename(tmp_path / "renamed-lane")
    assert groupb.originals(moved, work) == view
    assert json.loads((view / "inputs.json").read_text()) == expected
    assert all(groupb.sha(view / rel) == digest for rel, digest in expected.items())
    assert (view / source.relative_to(lane)).resolve().is_relative_to(moved)
    assert (view / "mods" / groupb.PATCHES / "optional").resolve().is_relative_to(moved)


@pytest.mark.parametrize("separator", ["=", " = "])
@pytest.mark.parametrize("mod_id", ["038480", "1"])
def test_beast_archive_metadata_accepts_ini_spacing(tmp_path, monkeypatch, separator, mod_id):
    from BeastRebuild import rebuild
    archive = tmp_path / "archive.zip"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("input.esp", b"upstream")
    archive.with_name(archive.name + ".meta").write_text(
        f"[General]\nfileID{separator}0467777\nmodID{separator}{mod_id}\n"
        "description = " + "10% value " * 100 + "\ndescription = duplicate\n")
    monkeypatch.setattr(rebuild, "ARCHIVES", {"test": (467777, archive.name, groupb.sha(archive))})
    if int(mod_id) != 38480:
        with pytest.raises(ValueError, match="Wrong Nexus metadata"):
            rebuild.unpack(tmp_path, tmp_path / "work")
    else:
        roots = rebuild.unpack(tmp_path, tmp_path / "work")
        assert (roots["test"] / "input.esp").read_bytes() == b"upstream"


@pytest.mark.skipif(not (groupb.ROOT / ".scratch/groupb/combined/first/out").is_dir(),
                    reason="Requires the staged Group B pass and local Papyrus toolchain")
def test_staged_output_carries_both_sda_fixes(tmp_path):
    work = groupb.ROOT / ".scratch/groupb/combined"
    out = work / "first/out" / groupb.PATCHES
    upstream = work / "first/steps/serana/state/sda441/SeranaDialogAddon.esp"
    project = groupb.ROOT / "tools/fix/serana/SeranaRebase"
    subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(project), "--", "dump",
                    str(tmp_path / "records"), f"upstream={upstream}", f"staged={out / groupb.GP}",
                    "--", "74A855:SeranaDialogAddon.esp"], check=True, capture_output=True)
    record_dir = next((tmp_path / "records").iterdir())
    before = (record_dir / "upstream.txt").read_text()
    after = (record_dir / "staged.txt").read_text()
    assert "IPerkGetter 74A854:SeranaDialogAddon.esp" in after
    assert "10D969:Skyrim.esm" in before
    assert after == before.replace("10D969:Skyrim.esm", "74A854:SeranaDialogAddon.esp")

    from paths import local_path
    compiled = out / "Scripts/DLC1SeranaLevelingScript.pex"
    subprocess.run([str(local_path("papyrus_export")), str(compiled), "--psc", str(tmp_path),
                    "--no-debug-line"], check=True, capture_output=True)
    text = (tmp_path / "DLC1SeranaLevelingScript.psc").read_text().lower()
    stage4 = re.search(r"elseif currentlevel >= stage4\b(.*?)elseif currentlevel >= stage3\b",
                       text, re.DOTALL).group(1)
    for spell in ("crvampiredrain03", "crvampiredrain04", "crvampiredrain05"):
        assert stage4.count(f"self.removespell({spell})") == 1
    assert "self.addspell(crvampiredrain06" in stage4
    for stage, threshold in enumerate((10, 20, 30, 40, 50), start=1):
        assert re.search(rf"\bint property stage{stage} = {threshold} auto\b", text)
    assert "function oncombatstatechange(" in text
    targets = {target.relative_to(groupb.ROOT / "MO2").as_posix()
               for _, target in groupb.install_plan(groupb.ROOT / "MO2", work / "first/out")}
    assert "mods/Elder Souls - Patches/Scripts/DLC1SeranaLevelingScript.pex" in targets
