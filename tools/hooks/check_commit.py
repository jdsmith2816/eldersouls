"""Run commit checks against the selected index, not unstaged working files."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def main() -> int:
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    env = os.environ.copy()
    env["GIT_DIR"] = subprocess.check_output(["git", "rev-parse", "--absolute-git-dir"], text=True).strip()
    if env.get("GIT_INDEX_FILE"):
        env["GIT_INDEX_FILE"] = str(Path(env["GIT_INDEX_FILE"]).resolve())
    with tempfile.TemporaryDirectory(prefix="es-commit-") as temporary:
        snapshot = Path(temporary)
        subprocess.run(["git", "checkout-index", "--all", "--prefix", snapshot.as_posix() + "/"],
                       cwd=root, env=env, check=True)
        commands = [
            ["tools/check_paths.py", "--index", "--local-config", str(root / "tools/local.toml")],
            ["tools/upgrade/fixes.py", "check"],
        ]
        env["GIT_WORK_TREE"] = str(snapshot)
        for command in commands:
            result = subprocess.run([sys.executable, *command], cwd=snapshot, env=env)
            if result.returncode:
                return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
