from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "plugins/elder-souls-death"
sys.path.insert(0, str(PLUGIN / "tools"))
from build_entries import domain_header


def test_native_door_filter_matches_realm_policy():
    expected = domain_header(ROOT / "tools/recreate/death/realm_policy.json")
    actual = (PLUGIN / "src/RealmDomains.h").read_text(encoding="utf-8")
    assert actual == expected, "Run python plugins/elder-souls-death/tools/build_entries.py --domains-only"
