"""Build twice and compare every distributed HUD and filtered-MCM artifact byte for byte."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    runs = []
    for number in (1, 2):
        with (args.output / f"rebuild-{number}.log").open("w", encoding="utf-8") as log:
            subprocess.run([sys.executable, str(HERE / "build.py"), "--ffdec", str(args.ffdec)],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        audit = json.loads((HERE / "dist/build-audit.json").read_text(encoding="utf-8"))
        actual = {}
        for prefix, entries in (("", audit["artifacts"]), ("mcm/", audit["mcmArtifacts"])):
            for name, expected in entries.items():
                relative = prefix + name
                digest = hashlib.sha256((HERE / "dist" / relative).read_bytes()).hexdigest()
                if digest != expected:
                    raise ValueError(f"Build audit does not describe the actual file: {relative}")
                actual[relative] = digest
        runs.append(actual)
        (args.output / f"rebuild-{number}.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    names = set(runs[0]) | set(runs[1])
    differences = {name: [run.get(name) for run in runs] for name in names if runs[0].get(name) != runs[1].get(name)}
    result = {"identical": not differences, "artifacts": runs[1], "differences": differences}
    (args.output / "rebuild.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"identical": not differences, "files": len(runs[1]), "differences": differences}, indent=2))
    if differences:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
