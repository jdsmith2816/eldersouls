"""Run offline checks that do not need an instance, local configuration, or scratch inputs.

Run each test file in a fresh process so sibling modules with the same name do not collide.
The exclusions were established in a clean worktree; each reason describes the missing input.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {
    "tools/dev/test_lane_sync.py": "Imports the download client, which requires local Wabbajack configuration.",
    "tools/fix/monsters/test_plan.py": "An instance-dependent row generator, not an automated test suite.",
    "tools/fix/monsters/test_runtime_rows.py": "Requires .scratch/monsters-fix/missing/unresolved-tests.json.",
    "tools/recreate/ezmenu/test_devbench.py": "A live-game dialogue script, not an offline test suite.",
    "tools/upgrade/test_apply.py": "Imports the download client, which requires local Wabbajack configuration.",
    "tools/upgrade/test_apply_ui.py": "Imports the download client, which requires local Wabbajack configuration.",
    "tools/upgrade/test_creation_kit.py": "Imports the download client, which requires local Wabbajack configuration.",
    "tools/upgrade/test_fixes.py": "Its metadata fixtures import the local-config-dependent installer.",
    "tools/upgrade/test_install_tools.py": "Imports the download client, which requires local Wabbajack configuration.",
    "tools/upgrade/test_stale_forwards.py": "Creates fixtures inside an existing .scratch directory and needs bundled 7z.",
    "tools/upgrade/test_stock_game.py": "Imports the download client, which requires local Wabbajack configuration.",
    "tools/wabbajack/test_wabbajack.py": "Requires the locally configured Wabbajack bundled 7z executable.",
}


def main() -> int:
    env = {**os.environ, "ES_TESTING": "1", "PYTHONPATH": str(ROOT)}
    for script in ("ng_abi_lint.py", "audit_ids.py"):
        result = subprocess.run([sys.executable, f"tools/re/{script}", "--self-test"], cwd=ROOT, env=env)
        if result.returncode:
            return result.returncode
    files = subprocess.check_output(["git", "ls-files", "-z", "**/test_*.py"], cwd=ROOT).decode().split("\0")
    failed = False
    for name in sorted(filter(None, files)):
        if name in EXCLUDED:
            print(f"Excluded {name}: {EXCLUDED[name]}", flush=True)
            continue
        print(f"Testing {name}", flush=True)
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", name], cwd=ROOT, env=env)
        failed |= result.returncode != 0
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
