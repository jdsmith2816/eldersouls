"""Install audited CK-only loaders into an isolated authoring profile."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "upgrade"))
import apply
from paths import GAME, MO2, ORIGINAL, ROOT, instance_processes

PROFILE = "FaceGen - Classic"
MOD = "FaceGen - Authoring Loaders (do not ship)"
LOADERS = {"adult": "SynthNPCsWithFaces.esp", "children": "FaceGenChildren.esp", "astrid": "FaceGenAstridEnd.esp"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pass_name", choices=LOADERS)
    args = parser.parse_args()
    if MO2 == ORIGINAL or instance_processes():
        raise SystemExit("Select the closed Classic instance (not lanes/original).")
    state = ROOT / ".scratch" / "facegen"
    target = MO2 / "mods" / MOD
    target.mkdir(parents=True, exist_ok=True)
    for name in LOADERS.values():
        shutil.copy2(state / "audited" / name, target / name)
    (target / "meta.ini").write_text("[General]\nnotes=Generation-only CK inputs. Never enable in a release or dev profile.\n")
    source = MO2 / "profiles" / "1. Elder Souls"
    profile = MO2 / "profiles" / PROFILE
    profile.mkdir(exist_ok=True)
    for name in ["Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini", "CreationKit.ini", "CreationKitCustom.ini", "archives.txt", "settings.ini"]:
        if (source / name).exists() and not (profile / name).exists():
            shutil.copy2(source / name, profile / name)
    lines = (source / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    (profile / "modlist.txt").write_text("\n".join(["+" + MOD, *lines]) + "\n", encoding="utf-8")
    for name in ["plugins.txt", "loadorder.txt"]:
        lines = (source / name).read_text(encoding="utf-8-sig").splitlines()
        lines = [line for line in lines if line.lstrip("*") not in LOADERS.values()]
        lines += [("*" if name == "plugins.txt" else "") + LOADERS[args.pass_name]]
        (profile / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    for name in ["CreationKit.ini", "CreationKitCustom.ini"]:
        path = profile / name
        text = path.read_text(encoding="utf-8-sig")
        text = apply.pin_section(text, ("General", "bAllowMultipleMasterLoads"), 1, "ini")
        adapter = apply.read_meta(GAME / "CreationKitCustom.ini").get("Display", "iAdapter",
            fallback=apply.read_meta(GAME / "CreationKit.ini").get("Display", "iAdapter", fallback="0"))
        text = apply.pin_section(text, ("Display", "iAdapter"), adapter, "ini")
        text = apply.pin_section(text, ("FaceGen", "uTintMaskResolution"), 2048, "ini")
        path.write_text(text, encoding="utf-8")
    for path in (MO2 / "overwrite").rglob("*"):
        if path.is_file() and "facegendata" in path.as_posix().casefold():
            raise SystemExit(f"The export destination already contains FaceGen: {path}")
    print(f"Prepared {PROFILE} with {LOADERS[args.pass_name]}; overwrite contains no FaceGen.")


if __name__ == "__main__":
    main()
