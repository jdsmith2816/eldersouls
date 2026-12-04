"""List archive-backed assets and generated outputs before a Wabbajack inline-report review."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / ".scratch/monsters-fix/build"


def main() -> None:
    built = json.loads((WORK / "report.json").read_text())
    backed = []
    for row in json.loads((HERE / "restorations.json").read_text()):
        if built["files"].get(row["data_path"]) != row["sha256"]:
            raise ValueError(f"Restoration output no longer matches its archive member: {row['data_path']}")
        backed.append({"output": row["data_path"], "sha256": row["sha256"], "archive": row["archive"],
                       "member": row["member"], "nexus_mod": row["mod_id"], "nexus_file": row["file_id"]})
    result = {
        "wabbajack_compile_run": False,
        "meaning": "Expected provenance, not an actual InlineFile classification. Review the next Wabbajack compile report.",
        "archive_backed_must_not_inline": backed,
        "generated_pex": {p: h for p, h in built["files"].items() if p.lower().endswith(".pex")},
        "generated_inactive_merge_input": {p: h for p, h in built["files"].items() if p.lower().endswith(".esp")},
        "modified_source_and_merged_plugins": built["record_outputs"],
        "derived_models": [row["mesh"] for row in json.loads((HERE / "asset-corrections.json").read_text())["mesh_patches"]],
        "review_rule": "The six Monsters PEX files and inactive fixes input are expected generated outputs. Modified upstream plugins and three edited NIFs may be binary-patched from archives or inlined; inspect their actual compile directives.",
    }
    (WORK / "inline-expectations.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Verified {len(backed)} exact archive-backed outputs; listed {len(result['generated_pex'])} generated PEX files and the inactive merge input")


if __name__ == "__main__":
    main()
