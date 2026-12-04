"""Verify compiled MCM flags and startup log calls without running Skyrim."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
from paths import local_path


def verify(assembler: Path, output: Path) -> dict:
    audit = json.loads((HERE / "dist/build-audit.json").read_text(encoding="utf-8"))
    scripts = {"sqm_menuscript": HERE / "dist/mcm/scripts/sqm_menuscript.pex",
               "SKI_ConfigMenu": HERE / "dist/mcm/scripts/SKI_ConfigMenu.pex",
               "ESUI_Player": HERE / "dist/scripts/ESUI_Player.pex"}
    exports = {}
    with tempfile.TemporaryDirectory(prefix="es-ui-pex-verify-") as directory:
        work = Path(directory)
        for name, path in scripts.items():
            shutil.copyfile(path, work / (name + ".pex"))
            subprocess.run([str(assembler), name, "-D"], cwd=work, check=True, capture_output=True, text=True)
            exports[name] = (work / (name + ".disassemble.pas")).read_text(encoding="utf-8")
    sqm, skyui, player = (exports[name] for name in scripts)
    if len(re.findall(r'CallMethod AddToggleOption self \S+ "Fade Out On/Off" False 1\b', sqm)) != 1:
        raise ValueError("The compiled SQM fade toggle is not off and disabled")
    options = "ICON_SIZE|ORIENTATION|HORIZONTAL_ANCHOR|VERTICAL_ANCHOR|GROUP_COUNT|XOFFSET|YOFFSET"
    if len(re.findall(r'CallMethod Add(?:Text|Slider)OptionST self \S+ "EFFECT_WIDGET_(?:' + options + r')"[^\n]* 1\s+;', skyui)) != 7:
        raise ValueError("The compiled SkyUI fixed-layout options are not all disabled")
    if len(re.findall(r'CallMethod SetOptionFlagsST self \S+ 1 True "EFFECT_WIDGET_ICON_SIZE"', skyui)) != 2:
        raise ValueError("SkyUI can re-enable the fixed icon-size control")
    if len(re.findall(r'CallMethod SetOptionFlagsST self \S+ _effectWidgetFlags True "EFFECT_WIDGET_MIN_TIME_LEFT"', skyui)) != 2:
        raise ValueError("The minimum-duration control lost its original flag handling")
    calls = [line.strip().split(";")[0].strip() for line in player.splitlines() if "CallStatic miscutil WriteToFile" in line]
    if len(calls) != 2 or sum(line.endswith("False True") for line in calls) != 1 or sum(line.endswith("True True") for line in calls) != 1:
        raise ValueError("The compiled startup logger must truncate once and append timestamped held lines")
    if "Data/SKSE/Plugins/ElderSoulsUI-startup-notifications.log" not in player:
        raise ValueError("The compiled startup log path changed")
    for name, path in scripts.items():
        relative = path.relative_to(HERE / "dist/mcm" if name != "ESUI_Player" else HERE / "dist").as_posix()
        entries = {key.lower(): value for key, value in audit["mcmArtifacts" if name != "ESUI_Player" else "artifacts"].items()}
        if hashlib.sha256(path.read_bytes()).hexdigest() != entries[relative.lower()]:
            raise ValueError(f"The build audit does not match {name}")
    report = {"passed": True, "method": "Disassemble the built PEX files and check their actual calls and operands. Native file creation and SKSE delivery still require the later game run.",
              "checks": ["SQM fade off and disabled", "Seven fixed-layout SkyUI options disabled", "Icon-size control remains disabled after enabled/default changes", "Minimum-duration flags unchanged", "Timestamped truncate and append logger calls"],
              "loggingCalls": calls, "scripts": {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in scripts.items()}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assembler", type=Path, default=local_path("steam_game") / "Papyrus Compiler/PapyrusAssembler.exe")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.assembler, args.output), indent=2))
