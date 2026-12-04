"""Prepare an isolated, pinned Synthesis FaceGen group in a closed Classic lane."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "upgrade"))
import apply
from install_tools import update_executables
from paths import GAME, MO2, ORIGINAL, ROOT, instance_processes

PROFILE = "Elder Souls FaceGen authoring"
PROFILE_ID = "d372293c-d6e1-4ca1-83d1-02b6b802864c"
REVISION = "4fcb79fced0f0d56b86cb67fb0dce86c7ebda296"


def main() -> None:
    if MO2 == ORIGINAL or instance_processes():
        raise SystemExit("Select the closed Classic instance (not lanes/original).")
    state = ROOT / ".scratch" / "facegen"
    state.mkdir(parents=True, exist_ok=True)
    tool = MO2 / "tools" / "Synthesis"
    path = tool / "PipelineSettings.json"
    saved = state / "PipelineSettings.before-facegen.json"
    if not saved.exists():
        shutil.copy2(path, saved)
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    if settings.get("Version", 1) == 1:
        for profile in settings["Profiles"]:
            profile["Groups"] = [{"On": True, "Name": "Synthesis", "Expanded": True,
                                  "Patchers": profile.pop("Patchers"), "BlacklistedMods": []}]
        settings["Version"] = 2
    patcher = {
        "$type": "Synthesis.Bethesda.Execution.Settings.GithubPatcherSettings, Synthesis.Bethesda.Execution",
        "ID": "925403bc-a0aa-4f76-a784-5bbb5ab63e38",
        "RemoteRepoPath": "https://github.com/gabriel-andreescu/Synth-NPCs-Face-Data",
        "SelectedProjectSubpath": "SynthNPCsWithFaces/SynthNPCsWithFaces.csproj",
        "PatcherVersioning": "Commit", "TargetCommit": REVISION,
        "LatestTag": False, "FollowDefaultBranch": False, "AutoUpdateToBranchTip": False,
        "MutagenVersionType": "Manual", "ManualMutagenVersion": "0.42.0",
        "SynthesisVersionType": "Manual", "ManualSynthesisVersion": "0.26.0",
        "On": True, "Nickname": "NPCs Face Data pinned generation-only",
    }
    profile = {"Nickname": PROFILE, "ID": PROFILE_ID, "TargetRelease": "SkyrimSE",
               "Groups": [{"On": True, "Name": "SynthNPCsWithFaces", "Expanded": True,
                           "Patchers": [patcher], "BlacklistedMods": []}],
               "MutagenVersioning": "Manual", "MutagenManualVersion": "0.42.0",
               "SynthesisVersioning": "Manual", "SynthesisManualVersion": "0.26.0",
               "DataPathOverride": str(GAME / "Data"), "UpdateLoadOrderAfterRun": False,
               "ExportAsMasterFiles": False, "IgnoreMissingMods": False}
    settings["Profiles"] = [p for p in settings["Profiles"] if p["ID"] != PROFILE_ID] + [profile]
    pending = path.with_suffix(".facegen-pending")
    pending.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)
    update_executables([{"title": "Synthesis FaceGen", "binary": "{MO2}/tools/Synthesis/Synthesis.exe",
                         "working_directory": "{MO2}/tools/Synthesis",
                         "arguments": f'start -p "{PROFILE_ID}"', "hide": False}], state, False)
    runtime = MO2 / "mods" / "Elder Souls - Patches" / "Synthesis.esp"
    fingerprint = state / "runtime-synthesis.sha256"
    actual = hashlib.sha256(runtime.read_bytes()).hexdigest()
    if fingerprint.exists() and fingerprint.read_text().strip() != actual:
        raise SystemExit("Runtime Synthesis.esp changed since FaceGen preparation.")
    fingerprint.write_text(actual + "\n")
    print(f"Prepared {PROFILE}, group SynthNPCsWithFaces, pinned {REVISION}.")
    print(f"Runtime Synthesis.esp SHA-256 {actual}; no runtime output selected.")


if __name__ == "__main__":
    main()
