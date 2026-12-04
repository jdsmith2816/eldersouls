"""Install the built HUD in Dev - Classic without changing the release profile."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
from paths import MO2, instance_processes
sys.path.insert(0, str(HERE.parents[1] / "upgrade"))
import apply as upgrade


def main():
    if instance_processes():
        raise SystemExit("Close your own MO2/Skyrim session through tools/dev/lane.py first")
    audit = json.loads((HERE / "dist/build-audit.json").read_text(encoding="utf-8"))
    for base, files in ((HERE / "dist", audit["artifacts"]), (HERE / "dist/mcm", audit["mcmArtifacts"])):
        for name, expected in files.items():
            if hashlib.sha256((base / name).read_bytes()).hexdigest() != expected:
                raise ValueError(f"Built artifact changed: {base / name}")
    manifest = upgrade.load_manifest()
    mcm_name = audit["mcmModName"]
    mods = [entry for entry in manifest["mod"] if entry["name"] in {mcm_name, "Elder Souls - UI"}]
    for entry in mods:
        upgrade.install(entry, False)
    profile = MO2 / "profiles/Dev - Classic"
    disabled = ({entry["name"] for entry in manifest["disable"] if upgrade.matches_profile(entry, profile)}
                | {name for entry in mods for name in entry.get("replaces", [])})
    upgrade.update_modlist(profile / "modlist.txt", mods, disabled, False)
    upgrade.update_plugins(profile, [entry for entry in manifest["plugin"]
                                    if entry.get("mod") == "Elder Souls - UI"], False)
    print(f"Installed {len(audit['artifacts'])} UI artifacts and the filtered MCM successor; enabled only in Dev - Classic")


if __name__ == "__main__":
    main()
