import json
from pathlib import Path
import struct
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backport import reconcile
from esp_edit import Plugin


def record(tag, fid, fields):
    body = b"".join(t + struct.pack("<H", len(d)) + d for t, d in fields)
    return tag + struct.pack("<IIIIHH", len(body), 0, fid, 0, 44, 0) + body


def plugin(path, tag, fid, fields, masters):
    header = [(b"HEDR", struct.pack("<fII", 1.7, 1, 0x900))]
    for master in masters:
        header += [(b"MAST", master.encode() + b"\0"), (b"DATA", bytes(8))]
    body = record(tag, fid, fields)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(record(b"TES4", 0, header) + b"GRUP" +
                     struct.pack("<I", len(body) + 24) + tag + bytes(12) + body)


def form_key(fid, masters, name):
    return f"{fid & 0xffffff:06X}:{(masters + [name])[fid >> 24]}"


@pytest.mark.parametrize("identity", [0x19947, 0x19949, 0x800])
@pytest.mark.parametrize("masters", [["Skyrim.esm", "Dawnguard.esm"],
                                     ["Dawnguard.esm", "Skyrim.esm"]])
def test_amulet_races_survive_reconcile_with_current_models(tmp_path, identity, masters):
    original = tmp_path / "old/Reliquary of Myth.esp"
    latest = tmp_path / "new/Reliquary of Myth.esp"
    output = tmp_path / "staged/Reliquary of Myth.esp"
    fid = masters.index("Dawnguard.esm") << 24 | identity
    nord = masters.index("Skyrim.esm") << 24 | 0x13746
    dlc_nord = masters.index("Dawnguard.esm") << 24 | 0xE88A
    stable = [(b"EDID", b"VampireAmuletAA\0"), (b"BOD2", bytes(8)),
              (b"RNAM", struct.pack("<I", nord)), (b"DNAM", bytes(12))]
    old_models = [(b"MOD2", b"old-male.nif\0"), (b"MO2T", b"old-hash"),
                  (b"MOD3", b"old-female.nif\0"), (b"MO3T", b"old-female-hash")]
    chosen_models = [(b"MOD2", b"chosen-male.nif\0"), (b"MO2T", b"chosen-hash"),
                     (b"MOD3", b"chosen-female.nif\0"), (b"MO3T", b"chosen-female-hash")]
    races = [(b"MODL", struct.pack("<I", key)) for key in (nord, dlc_nord)]
    plugin(original, b"ARMA", fid, stable + old_models + races, masters)
    plugin(latest, b"ARMA", fid, stable + chosen_models + races[:1], masters)
    reconcile(original, latest, output)
    staged = Plugin(output)
    addon, = staged.records()
    assert staged.masters == masters
    assert form_key(addon.fid, staged.masters, output.name) == f"{identity:06X}:Dawnguard.esm"
    assert [form_key(struct.unpack("<I", d)[0], staged.masters, output.name)
            for t, d in addon.subs if t == b"MODL"] == ["013746:Skyrim.esm", "00E88A:Dawnguard.esm"]
    assert [(t, d) for t, d in addon.subs if t != b"MODL"] == stable + chosen_models


def test_model_modl_still_uses_current_mesh(tmp_path):
    original, latest, output = [tmp_path / name / "Example.esp" for name in ("old", "new", "out")]
    stable = [(b"EDID", b"Armor\0"), (b"DATA", bytes(8))]
    plugin(original, b"ARMO", 0x800, stable + [(b"MODL", b"old.nif\0")], [])
    plugin(latest, b"ARMO", 0x800, stable + [(b"MODL", b"chosen.nif\0")], [])
    reconcile(original, latest, output)
    armor, = Plugin(output).records()
    assert armor.subs == stable + [(b"MODL", b"chosen.nif\0")]


def test_staged_armor_addons_match_153_races_and_keep_installed_fields(tmp_path):
    root = Path(__file__).resolve().parents[3]
    paths = [
        root / "lanes/original/mods/Reliquary of Myth - Artifact Overhaul/Reliquary of Myth.esp",
        root / "MO2/mods/Reliquary of Myth - Artifact Overhaul (1.6.1170)/Reliquary of Myth.esp",
        root / ".scratch/groupb/combined/first/out/Reliquary of Myth - Artifact Overhaul/Reliquary of Myth.esp",
    ]
    exporter = root / "tools/upgrade/StaleForwards/bin/Debug/net9.0/StaleForwards.dll"
    if not exporter.is_file() or not all(path.is_file() for path in paths):
        pytest.skip("Requires the original lane, installed RoM and staged Group B output")
    targets = [f"{identity}:Skyrim.esm" for identity in
               ("02D74D", "02D750", "02D754", "02D75B", "06B511", "078B15")]
    targets += ["019947:Dawnguard.esm", "019949:Dawnguard.esm"]
    targets += [f"{identity}:Reliquary of Myth.esp" for identity in
                ("2C58AA", "353569", "35356C", "353572", "35D77A", "35D77B")]
    plan, output = tmp_path / "plan.json", tmp_path / "records.jsonl"
    plan.write_text(json.dumps({"paths": [str(path) for path in paths], "targets": targets}))
    subprocess.run(["dotnet", str(exporter), str(plan), str(output)],
                   check=True, capture_output=True)
    records, headers = {}, {}
    for line in output.read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line)
        if row.get("header"):
            headers[row["path"]] = row
        else:
            records.setdefault(row["path"], {})[row["key"].lower()] = row["fields"]
    baseline, installed, staged = [records[str(path)] for path in paths]
    assert set(baseline) == set(installed) == set(staged) == {key.lower() for key in targets}
    assert all(headers[str(path)]["masters"] == headers[str(paths[0])]["masters"] for path in paths)
    for identity in baseline:
        expected = dict(installed[identity])
        expected["AdditionalRaces"] = baseline[identity]["AdditionalRaces"]
        assert staged[identity] == expected, identity
