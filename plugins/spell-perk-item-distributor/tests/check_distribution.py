"""Read a fresh Lydia's deterministic SPID review distribution through DevBench.

Run with SPIDReview_DISTR.ini installed in the claimed flat lane. This never saves.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/dev"))
from devbench_rows import call, reference


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8923)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    def papyrus(script: str, function: str, values: list, target: dict):
        result = call("papyrus", {"action": "call", "script": script, "function": function,
            "args": values, "self": target}, args.out, function, port=args.port)
        assert result.get("called"), result
        return result["returned"]

    npc = papyrus("ObjectReference", "PlaceAtMe", [{"form": "0xA2C8E"}, 1, False, False], {"form": "0x14"})
    target = reference(npc)
    snapshot = {
        "spell": papyrus("Actor", "HasSpell", [{"form": "0x21143"}], target),
        "perk": papyrus("Actor", "HasPerk", [{"form": "0xF2CA6"}], target),
        "item_count": papyrus("ObjectReference", "GetItemCount", [{"form": "0x5ACE4"}], target),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "snapshot.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    assert snapshot == {"spell": True, "perk": True, "item_count": 7}, snapshot
    print(json.dumps(snapshot))


if __name__ == "__main__":
    main()
