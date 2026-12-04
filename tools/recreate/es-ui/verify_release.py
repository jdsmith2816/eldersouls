"""Verify the real UI manifest selection and migrate temporary profile copies only."""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "upgrade"))
import apply as upgrade


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(output: Path) -> dict:
    manifest = upgrade.load_manifest()
    ui = next(entry for entry in manifest["mod"] if entry["name"] == "Elder Souls - UI")
    mcm = next(entry for entry in manifest["mod"] if entry.get("source") == "tools/recreate/es-ui/dist/mcm")
    mods = [mcm, ui]
    payloads = {entry["name"]: upgrade.select(upgrade.ROOT / entry["source"], entry.get("files")) for entry in mods}
    paths = {name.casefold() for files in payloads.values() for name in files}
    required = {"interface/hudmenu.swf", "interface/startmenu.swf", "interface/statsmenu.swf",
                "interface/racesex_menu.swf", "interface/racemenu/bottombar.swf", "interface/dialoguemenu.swf",
                "scripts/esui_player.pex", "scripts/sqm_menuscript.pex", "scripts/ski_configmenu.pex", "skse/plugins/eldersoulsui.dll",
                "elder souls - ui.esp", "elder souls - mcm config patch.esp"}
    if missing := required - paths:
        raise ValueError(f"UI manifest omits required files: {sorted(missing)}")
    if any(name.startswith("meshes/interface/logo/") for name in paths):
        raise ValueError("The UI must not replace the main-menu logo meshes; empty or culled logos crash MistMenu")
    if any(name.startswith(("music/", "sound/")) for name in paths):
        raise ValueError("The UI manifest must not replace the existing music")
    retired = {"lih_main.pex", "lih_configmenu.pex", "wm_goldcountquestscript.pex", "wm_mcmscript.pex"}
    if any(Path(name).name.lower() in retired for name in payloads[mcm["name"]]):
        raise ValueError("The filtered successor retains a retired writer")
    if any(entry["mod"] == "Elder Souls - MCM Configuration" for entry in manifest.get("remove", [])):
        raise ValueError("The UI migration must not mutate the shared original MCM folder")
    if any(any(key.startswith("Papyrus.") for key in pin["set"]) for pin in manifest.get("pin", [])):
        raise ValueError("The UI migration must preserve each profile's Papyrus logging settings")
    plugins = [entry for entry in manifest["plugin"] if entry.get("mod") == ui["name"]]
    sources = [profile for profile in (upgrade.MO2 / "profiles").iterdir() if profile.is_dir()]
    originals = {path: sha256(path) for profile in sources for path in profile.iterdir() if path.is_file()}
    original_mcm = upgrade.MO2 / "mods/Elder Souls - MCM Configuration"
    mcm_originals = {path: sha256(path) for path in original_mcm.rglob("*") if path.is_file()}
    results = []
    with tempfile.TemporaryDirectory(prefix="es-ui-release-") as directory, redirect_stdout(io.StringIO()):
        root = Path(directory)
        for source in sorted(sources):
            target = root / source.name
            target.mkdir()
            for name in ("modlist.txt", "plugins.txt", "loadorder.txt", "Skyrim.ini"):
                shutil.copyfile(source / name, target / name)
            selected = [entry for entry in mods if upgrade.matches_profile(entry, target)]
            disabled = ({entry["name"] for entry in manifest["disable"] if upgrade.matches_profile(entry, target)}
                        | {name for entry in selected for name in entry.get("replaces", [])})
            if selected:
                upgrade.update_modlist(target / "modlist.txt", selected, disabled, False)
                upgrade.update_plugins(target, plugins, False)
                lines = (target / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
                if "+Elder Souls - UI" not in lines or "+" + mcm["name"] not in lines or "+Elder Souls - MCM Configuration" in lines:
                    raise ValueError(f"{source.name}: UI and the filtered successor must replace the original MCM")
                index = lines.index("+Elder Souls - UI")
                for provider in ("Customizable UI Replacer", "Elder Souls - Controlmap", "Dear Diary - Custom Skills Fix",
                                 "Race Menu (1.6.1170)", "EZ2C Dialogue Menu (Recreation)", "Elder Souls - Main Menu Replacer"):
                    if "+" + provider in lines and lines.index("+" + provider) < index:
                        raise ValueError(f"{source.name}: {provider} would override UI")
                active = {line[1:] for line in (target / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")}
                for entry in plugins:
                    if (entry["name"] in active) != entry["enabled"]:
                        raise ValueError(f"{source.name}: incorrect plugin state for {entry['name']}")
            first = {path.name: path.read_bytes() for path in target.iterdir()}
            if selected:
                upgrade.update_modlist(target / "modlist.txt", selected, disabled, False)
                upgrade.update_plugins(target, plugins, False)
            if first != {path.name: path.read_bytes() for path in target.iterdir()}:
                raise ValueError(f"{source.name}: migration is not idempotent")
            changes = [name for name, data in first.items() if data != (source / name).read_bytes()]
            if not selected and changes:
                raise ValueError(f"{source.name}: the UI migration changed an excluded profile")
            if (target / "Skyrim.ini").read_bytes() != (source / "Skyrim.ini").read_bytes():
                raise ValueError(f"{source.name}: Papyrus logging defaults changed")
            results.append({"profile": source.name, "selected": bool(selected), "passed": True, "idempotent": True, "changedFiles": changes})
    if originals != {path: sha256(path) for path in originals} or mcm_originals != {path: sha256(path) for path in mcm_originals}:
        raise ValueError("A real profile or original MCM file changed during the offline verification")
    report = {"passed": True, "appliedToInstance": False, "profiles": results,
              "selectedFiles": {mod: {name: sha256(path) for name, path in files.items()} for mod, files in payloads.items()},
              "pluginRows": plugins, "sourceProfilesUnchanged": True, "originalMcmUnchanged": True, "papyrusSettingsPreserved": True}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.output), indent=2))
