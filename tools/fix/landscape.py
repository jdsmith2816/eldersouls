"""Stage the pinned Classic terrain-edge repair. Never write to an instance."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/audit"))
import landscape_seams as seams

PLAN = Path(__file__).with_name("landscape") / "plan.json"
NAME = "Elder Souls - Landscape Fixes.esp"


def build(out: Path, plan_path: Path = PLAN) -> Path:
    out = out.resolve()
    if not out.is_relative_to((ROOT / ".scratch").resolve()):
        raise ValueError("Terrain fixes must be staged under .scratch, never in MO2")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    paths = [ROOT / entry["path"] for entry in plan["inputs"]]
    for path, entry in zip(paths, plan["inputs"]):
        if seams.digest(path) != entry["sha256"]:
            raise ValueError(f"Pinned terrain input changed: {entry['path']}. Review and rebase the plan.")
    out.mkdir(parents=True, exist_ok=True)
    selected = out / "selected-patch-plan.json"
    selected.write_text(json.dumps({**plan, "paths": [str(p) for p in paths]}, indent=2), encoding="utf-8")
    subprocess.run(["dotnet", "build", str(seams.PROJECT), "--nologo", "-v", "quiet"], check=True)
    plugin = out / "mod" / NAME
    subprocess.run(["dotnet", str(seams.DLL), "--build-patch", str(selected), str(plugin)], check=True)
    for path, entry in zip(paths, plan["inputs"]):
        if seams.digest(path) != entry["sha256"]:
            raise RuntimeError(f"Terrain input changed during build: {entry['path']}")
    print(json.dumps({"plugin": seams.relative(plugin), "sha256": seams.digest(plugin),
                      "installed": False}, indent=2))
    return plugin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/landscape")
    parser.add_argument("--plan", type=Path, default=PLAN, help="Reviewed hash-pinned plan; never installs the result")
    args = parser.parse_args()
    build(args.out, args.plan)
