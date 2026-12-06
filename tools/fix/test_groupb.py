"""Byte preservation and destination contracts for the ordered Group B pass."""
import json
import itertools
from collections import Counter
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


@pytest.mark.skipif(not (groupb.ROOT / ".scratch/groupb/combined/first/out").is_dir(),
                    reason="Requires the staged Group B pass and local Papyrus toolchain")
def test_staged_outfit_fragment_matches_sda_call_contract():
    from tools.audit import export_integrity, script_conflicts
    work = groupb.ROOT / ".scratch/groupb/combined/first"
    name = "DLC1_TIF__02010A71"
    patched = work / "out" / groupb.PATCHES / "Scripts" / (name + ".pex")
    source = work / "steps/serana/state/scripts" / name
    original = (source / (name + ".pex")).read_bytes()
    rebuilt = patched.read_bytes()
    assert not (patched.parent / "DLC1_NPCMentalModelScript.pex").exists()
    mental = export_integrity.read_input(
        ".scratch/groupb/combined/first/steps/serana/state/sda441/SeranaDialogAddon.bsa"
        "::scripts\\dlc1_npcmentalmodelscript.pex")
    contracts = {script_conflicts.digest(data): script_conflicts.script_contract(data)
                 for data in (original, rebuilt, mental)}
    provider = {"sha256": script_conflicts.digest(rebuilt)}
    mental_provider = {"sha256": script_conflicts.digest(mental)}
    scripts = {name.casefold(): [provider], "dlc1_npcmentalmodelscript": [mental_provider]}
    index = script_conflicts.object_index(scripts, contracts)
    before = script_conflicts.call_audit(
        {name.casefold(): [{"sha256": script_conflicts.digest(original)}]}, contracts, index)
    after = script_conflicts.call_audit(scripts, contracts, index)
    old_call = next(c for c in before[script_conflicts.digest(original)] if c["method"] == "checkoutfit")
    call = next(c for c in after[provider["sha256"]] if c["method"] == "checkoutfit")
    assert old_call["arity_mismatch"] and old_call["argument_count"] == 0
    assert not call["arity_mismatch"]
    assert call["expected_arguments"] == [2]
    assert call["arguments"][1] == {"kind": 5, "value": False}
    argument = call["arguments"][0]
    fragment = next(f for o in script_conflicts.papyrus.pex(rebuilt)["objects"]
                    for state in o["states"] for f in state["functions"]
                    if f["name"].casefold() == "fragment_0")
    assert argument["kind"] == 1
    assert any(i["op"] == "cast" and i["args"] == [argument, {"kind": 0, "value": None}]
               for i in fragment["instructions"])
    rows = export_integrity.compare_functions(
        original, rebuilt, (source / "exports" / (name + ".psc")).read_text(encoding="utf-8-sig"),
        (source / "source" / (name + ".psc")).read_text())
    assert next(r for r in rows if r["function"] == "::fragment_0")["status"] == "intended_change"
    assert all(r["status"] in ("unchanged", "identifier_only") for r in rows if r["function"] != "::fragment_0")
    targets = {target.relative_to(groupb.ROOT / "MO2").as_posix()
               for _, target in groupb.install_plan(groupb.ROOT / "MO2", work / "out")}
    assert "mods/Elder Souls - Patches/Scripts/DLC1_TIF__02010A71.pex" in targets


@pytest.mark.skipif(not (groupb.ROOT / ".scratch/groupb/combined/first/out").is_dir(),
                    reason="Requires the staged Group B pass")
def test_staged_serana_restores_starting_drain_on_original_alias(tmp_path):
    work = groupb.ROOT / ".scratch/groupb/combined/first"
    project = groupb.ROOT / "tools/fix/serana/SeranaRebase"
    subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(project), "--", "dump",
                    str(tmp_path / "records"),
                    f"upstream={work / 'steps/serana/state/sda441/SeranaDialogAddon.esp'}",
                    f"staged={work / 'out' / groupb.PATCHES / groupb.GP}",
                    "--", "002B6E:Dawnguard.esm"], check=True, capture_output=True)
    record_dir = next((tmp_path / "records").iterdir())
    def alias(text, ident):
        lines = text.splitlines()
        index = next(i for i, line in enumerate(lines) if line.strip() == f"ID => {ident}")
        indent = len(lines[index]) - len(lines[index].lstrip()) - 4
        start = max(i for i in range(index) if lines[i] == " " * indent + "[")
        end = next(i for i in range(index, len(lines)) if lines[i] == " " * indent + "]")
        return "\n".join(lines[start:end + 1])
    upstream = alias((record_dir / "upstream.txt").read_text(), 3)
    staged = alias((record_dir / "staged.txt").read_text(), 3)
    assert "011F32:Dawnguard.esm" not in upstream
    assert staged.count("011F32:Dawnguard.esm") == 1
    assert re.sub(r"(?m)^( +)\[\n +011F32:Dawnguard\.esm\n\1\]\n", "", staged) == upstream


def test_monster_receipt_refreshes_preserved_input_and_rejects_drift(tmp_path, monkeypatch):
    from monsters import install
    lane, work = tmp_path / "lane", tmp_path / "work"
    profile = lane / groupb.PROFILE
    profile.mkdir(parents=True)
    for name in ("modlist.txt", "plugins.txt", "loadorder.txt"):
        (profile / name).write_text("")
    source = lane / install.MERGED
    source.parent.mkdir(parents=True)
    plugin(source, b"first monster fix")
    receipt = tmp_path / "installed.json"
    monkeypatch.setattr(install, "INSTALLED", receipt)
    receipt.write_text(json.dumps({install.MERGED: groupb.sha(source)}))
    view = groupb.originals(lane, work)
    preserved = view / install.MERGED
    first = preserved.read_bytes()
    assert not preserved.parent.is_junction() and not preserved.parent.is_symlink()
    plugin(source, b"next monster fix")
    assert preserved.read_bytes() == first
    receipt.write_text(json.dumps({install.MERGED: groupb.sha(source)}))
    assert groupb.originals(lane, work) == view
    assert preserved.read_bytes() == source.read_bytes()
    pins = json.loads((view / "inputs.json").read_text())
    provenance = json.loads((view / "upstream-inputs.json").read_text())
    assert pins[install.MERGED] == groupb.sha(source)
    assert provenance[install.MERGED]["builder"] == "tools/fix/monsters"
    accepted = preserved.read_bytes()
    source.write_bytes(b"unrecorded change")
    with pytest.raises(ValueError, match="installation receipt"):
        groupb.originals(lane, work)
    assert preserved.read_bytes() == accepted


def test_monster_receipt_migrates_legacy_groupb_junction(tmp_path, monkeypatch):
    from monsters import install
    lane, view = tmp_path / "lane", tmp_path / "work/originals"
    source = lane / install.MERGED
    source.parent.mkdir(parents=True)
    plugin(source)
    target = view / install.MERGED
    groupb.junction(source.parent, target.parent)
    receipt = tmp_path / "installed.json"
    receipt.write_text(json.dumps({install.MERGED: groupb.sha(source)}))
    monkeypatch.setattr(install, "INSTALLED", receipt)
    pins = {}
    groupb.refresh_monsters(lane, view, pins)
    assert target.read_bytes() == source.read_bytes()
    assert not target.parent.is_junction() and not target.parent.is_symlink()
    assert pins == {install.MERGED: groupb.sha(source)}


@pytest.mark.skipif(not (groupb.ROOT / ".scratch/groupb/combined/first/out").is_dir(),
                    reason="Requires the staged Group B pass")
def test_staged_alex_fragment_matches_all_shipped_name_variants():
    from tools.audit import export_integrity, script_conflicts
    work = groupb.ROOT / ".scratch/groupb/combined/first"
    compiled = work / "out" / groupb.PATCHES / "Scripts/SDA__TIF__058A46D1.pex"
    rebuilt = compiled.read_bytes()
    assert not compiled.with_suffix(".psc").exists()
    obj = script_conflicts.script_contract(rebuilt)["objects"]["sda__tif__058a46d1"]
    assert obj["properties"]["fginterface"]["type"] == "sda_fgmaintenance"
    actual = export_integrity.functions(rebuilt)
    def comparable(fn):
        instructions = list(fn["instructions"])
        types = {name.casefold(): kind.casefold() for name, kind in fn["locals"]}
        for index in range(len(instructions) - 2, -1, -1):
            ins, following = instructions[index:index + 2]
            if ins["op"] != "cast" or ins["args"][1] != {"kind": 0, "value": None}:
                continue
            target = ins["args"][0]
            if types.get(target["value"].casefold()) != "actor":
                continue
            if (following["op"] != "callmethod"
                    or following["args"][0]["value"].casefold() != "cowgirlscene"
                    or following["args"][-1] != target):
                continue
            assert not any(target in item["args"] for item in instructions[index + 2:])
            instructions[index + 1] = {**following, "args": [*following["args"][:-1], ins["args"][1]]}
            del instructions[index]
        return export_integrity.body({**fn, "instructions": instructions}, True)
    reader = export_integrity.BsaReader(work / "steps/serana/state/sda441/SeranaDialogAddon.bsa")
    try:
        for name in ("TIF__05B34A71", "SDA__TIF__058953AE", "SDA__TIF__0600FB15",
                     "SDA__TIF__0600FB05", "SDA__TIF__0606B2B1", "MM__TIF__05239011"):
            expected = export_integrity.functions(reader.read("scripts\\" + name.casefold() + ".pex"))
            assert actual.keys() == expected.keys()
            for function in actual:
                assert script_conflicts.digest(json.dumps(comparable(actual[function]), sort_keys=True).encode()) == script_conflicts.digest(
                    json.dumps(comparable(expected[function]), sort_keys=True).encode())
    finally:
        reader.close()
    calls = [c for c in obj["calls"] if c["function"] == "::fragment_0"]
    assert [c["method"] for c in calls] == ["cowgirlscene", "getowningquest", "setstage"]
    assert calls[-1]["arguments"] == [{"kind": 3, "value": 15}]
    assert not (compiled.parent / "SDA_FGMaintenance.pex").exists()


@pytest.mark.skipif(not (groupb.ROOT / ".scratch/groupb/combined/first/out").is_dir(),
                    reason="Requires the staged Group B pass")
def test_staged_dawnbreaker_excludes_only_serana(tmp_path):
    """Reuse ForwardAudit's exhaustive predicate check on the generated records."""
    work = groupb.ROOT / ".scratch/groupb/combined/first"
    upstream = work / "out" / groupb.ROM / "Reliquary of Myth.esp"
    staged = work / "out" / groupb.PATCHES / groupb.GP
    keys = [0xFEE35, 0xFEE37, 0xFEE39, 0xFEFBC]
    conditions = []
    for path in (upstream, staged):
        plugin = groupb.Plugin(path)
        names = plugin.masters + [path.name]
        effects = {record.fid & 0xffffff: record for record in plugin.records()
                   if record.type == "MGEF" and names[record.fid >> 24].lower() == "skyrim.esm"}
        decoded = {}
        for key in keys:
            decoded[key] = []
            for tag, data in effects[key].subs:
                if tag != b"CTDA":
                    continue
                flags, comparison, function, parameter, run_on = (
                    data[0], struct.unpack_from("<f", data, 4)[0],
                    struct.unpack_from("<H", data, 8)[0],
                    struct.unpack_from("<I", data, 12)[0],
                    struct.unpack_from("<I", data, 20)[0])
                assert flags >> 5 == 0
                assert run_on == 0
                if function != 715:
                    parameter = (names[parameter >> 24].lower(), parameter & 0xffffff)
                decoded[key].append((flags, comparison, function, parameter, data[:12] + data[16:]))
        conditions.append(decoded)

    def evaluate(rows, actor):
        result, group = True, False
        for index, (flags, comparison, function, parameter, _) in enumerate(rows):
            if function == 72:
                assert parameter == ("dawnguard.esm", 0x2B6C)
                value = actor["serana"]
            elif function == 715:
                value = actor["is_undead"]
            elif function == 560:
                assert parameter in (("skyrim.esm", 0x13796), ("skyrim.esm", 0x13797))
                value = actor["undead_keyword" if parameter[1] == 0x13796 else "ghost_keyword"]
            elif function == 69:
                assert parameter == ("skyrim.esm", 0x1052A3)
                value = actor["excluded_race"]
            else:
                raise AssertionError(function)
            group = group or value == comparison
            if not flags & 1 or index == len(rows) - 1:
                result = result and group
                group = False
        return result

    for key in keys:
        old, new = conditions[0][key], conditions[1][key]
        assert new[0][:4] == (0, 0, 72, ("dawnguard.esm", 0x2B6C))
        assert new[1:] == old
        for bits in itertools.product([False, True], repeat=5):
            actor = dict(zip(("serana", "is_undead", "undead_keyword", "ghost_keyword", "excluded_race"), bits))
            assert evaluate(new, actor) == (evaluate(old, actor) and not actor["serana"]), (key, actor)

    subprocess.run(["dotnet", "run", "-c", "Release", "--project",
                    str(groupb.ROOT / "tools/fix/serana/SeranaRebase"), "--", "dump",
                    str(tmp_path / "records"), f"upstream={upstream}", f"staged={staged}",
                    "--", *(f"{key:06X}:Skyrim.esm" for key in keys)],
                   check=True, capture_output=True)
    for folder in (tmp_path / "records").iterdir():
        before = (folder / "upstream.txt").read_text()
        after = (folder / "staged.txt").read_text()
        before_record, before_links = before.split("\nCONDITIONS\n")[0], before.split("\nLINKS\n")[1]
        after_record, after_links = after.split("\nCONDITIONS\n")[0], after.split("\nLINKS\n")[1]
        pattern = r"(?ms)^    Conditions =>\n    \[\n.*?^    \]\n"
        assert re.sub(pattern, "", before_record) == re.sub(pattern, "", after_record)
        assert Counter(after_links.splitlines()) == Counter(before_links.splitlines()) + Counter([
            "  IReferenceableObjectGetter 002B6C:Dawnguard.esm", "  ISkyrimMajorRecordGetter Null"])


@pytest.mark.parametrize("drift", [None, "output", "installed", "lane", "references", "rerun", "open"])
def test_apply_staged_installs_only_verified_output(tmp_path, monkeypatch, drift):
    lane, work = tmp_path / "lane", tmp_path / "work"
    source = work / "first/out" / groupb.PATCHES / groupb.GP
    target = lane / "mods" / groupb.PATCHES / groupb.GP
    source.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True)
    flat_copy = tmp_path / "flat-General-Patch.esp"
    source.write_bytes(b"verified")
    target.write_bytes(b"original")
    flat_copy.hardlink_to(target)
    report = {
        "lane": str(lane), "outputs": groupb.hashes(work / "first/out"),
        "rerunByteIdentical": True, "newReferenceProblems": [], "applied": False,
        "installationBaseline": {target.relative_to(lane).as_posix(): groupb.sha(target)}}
    if drift == "output":
        source.write_bytes(b"tampered")
    elif drift == "installed":
        target.write_bytes(b"another fix")
    elif drift == "lane":
        report["lane"] = str(tmp_path / "another-lane")
    elif drift == "references":
        report["newReferenceProblems"] = ["new missing link"]
    elif drift == "rerun":
        report["rerunByteIdentical"] = False
    groupb.dump(work / "report.json", report)
    monkeypatch.setattr(groupb, "ROOT", tmp_path)
    monkeypatch.setattr(groupb, "SOURCE_MODS", ())
    monkeypatch.setattr(groupb, "running", lambda: [{"Name": "SkyrimSE.exe"}] if drift == "open" else [])
    if drift:
        previous = target.read_bytes()
        with pytest.raises(ValueError):
            groupb.apply_staged(lane, work)
        assert target.read_bytes() == previous
        assert flat_copy.read_bytes() == previous
        assert not json.loads((work / "report.json").read_text())["applied"]
    else:
        groupb.apply_staged(lane, work)
        assert target.read_bytes() == b"verified"
        assert flat_copy.read_bytes() == b"original"
        backups = list((tmp_path / ".scratch/groupb/backup").rglob("*.esp.*"))
        assert len(backups) == 1 and backups[0].read_bytes() == b"original"
        assert json.loads((work / "report.json").read_text())["applied"]
        groupb.apply_staged(lane, work)
        assert target.read_bytes() == b"verified"
        assert len(list((tmp_path / ".scratch/groupb/backup").rglob("*.esp.*"))) == 1


@pytest.mark.parametrize("name", ["ModOrganizer.exe", "SkyrimSE.exe", "DynDOLODx64.exe"])
def test_apply_guard_scopes_known_process_paths_to_selected_lane(tmp_path, monkeypatch, name):
    lane = tmp_path / "MO2"
    monkeypatch.setattr(groupb, "running", lambda: [
        {"Name": name, "ExecutablePath": str(tmp_path / "flat/Game" / name)}])
    groupb.closed(lane)
    monkeypatch.setattr(groupb, "running", lambda: [
        {"Name": name, "ExecutablePath": str(lane / "Stock Game" / name)}])
    with pytest.raises(ValueError, match="Close this lane"):
        groupb.closed(lane)
    monkeypatch.setattr(groupb, "running", lambda: [{"Name": name, "ExecutablePath": None}])
    with pytest.raises(ValueError, match="Close this lane"):
        groupb.closed(lane)
