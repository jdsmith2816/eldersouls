"""Read back the spectral effect compatibility override from the staged Group B output."""
import json
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[3]


def test_spectral_fields_preserve_every_isc_audio_and_effect_field(tmp_path):
    work = ROOT / ".scratch/groupb/combined/first"
    source = work / "out/Reliquary of Myth - Artifact Overhaul/RoM - Dragon Priest Masks Pack.esp"
    patch = work / "out/Elder Souls - Patches/Elder Souls - General Patch.esp"
    isc = ROOT / "MO2/mods/Immersive Sounds - Compendium/Immersive Sounds - Compendium.esp"
    if not source.is_file() or not patch.is_file():
        pytest.skip("Requires the staged Group B RoM pass")
    plan = tmp_path / "plan.json"
    output = tmp_path / "records.jsonl"
    plan.write_text(json.dumps({"paths": [str(p) for p in (source, isc, patch)],
                                "targets": ["10FC12:Skyrim.esm"]}))
    subprocess.run(["dotnet", str(ROOT / "tools/upgrade/StaleForwards/bin/Debug/net9.0/StaleForwards.dll"),
                    str(plan), str(output)], check=True, capture_output=True)
    records = {r["plugin"]: r["fields"] for line in output.read_text(encoding="utf-8-sig").splitlines()
               if not (r := json.loads(line)).get("header")}
    assert patch.name in records
    expected = dict(records[isc.name])
    for field in ("EditorID", "Description", "HitEffectArt", "Keywords"):
        expected[field] = records[source.name][field]
    assert records[patch.name] == expected
