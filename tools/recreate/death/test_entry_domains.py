from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "plugins/elder-souls-death"
sys.path.insert(0, str(PLUGIN / "tools"))
from write_packs import documents, gates_on_disk


def test_native_door_filter_matches_realm_policy():
    policy = json.loads((ROOT / "tools/recreate/death/realm_policy.json").read_text(encoding="utf-8"))
    expected = documents(policy, gates_on_disk())
    actual_files = sorted(path.name for path in (PLUGIN / "packs").glob("*.json"))
    assert actual_files == [f"{name}.json" for name in expected], "Run python plugins/elder-souls-death/tools/write_packs.py"
    for name, document in expected.items():
        actual = json.loads((PLUGIN / "packs" / f"{name}.json").read_text(encoding="utf-8"))
        assert actual["domains"] == document["domains"], name
        assert actual["flag_allowlist"] == document["flag_allowlist"], name
        assert actual.get("recovery_owners", []) == document.get("recovery_owners", []), name
        assert actual.get("unsafe_cells", []) == document.get("unsafe_cells", []), name
        assert actual["id"] == name
