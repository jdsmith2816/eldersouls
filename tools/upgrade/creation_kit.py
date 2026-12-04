"""Deploy the Steam Creation Kit and pinned CKPE into a closed authoring lane.

The deployment stays installed: stock_game.py assemble keeps it and compile.py never ships it.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import apply
from install_tools import update_executables
from paths import EDITOR_DEPLOYMENT, GAME, MO2, ORIGINAL, ROOT, instance_processes, local_path

CKPE = {
    834144: "0a37f827127ca9c604922a8f106bb48951736aeb53b44b548094d9c7ba8d3731",
    797613: "bf0eb69e195998e3e4d6e88d3acb772ffaf25e9220be4114fbd3ab78ba6231d2",
}
STEAM_FILES = ["CreationKit.exe", "CreationKit.ini", "CreationKitPrefs.ini",
               "flowchartx64.dll", "p4com64.dll"]
FACEGEN = {"bDisableAutoFaceGen": True, "bDisableExportDDS": False,
           "bDisableExportTGA": True, "bDisableExportNIF": False,
           "uTintMaskResolution": 2048}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=int, help="Pin the authoring editor's DXGI adapter index")
    args = parser.parse_args()
    if MO2 == ORIGINAL:
        raise SystemExit("The 1.5.3 reference lanes/original is read-only; select the Classic instance.")
    processes = instance_processes()
    if processes:
        raise SystemExit(f"Close the running lane through tools/dev/lane.py first: {processes}")
    if not ctypes.windll.kernel32.IsProcessorFeaturePresent(40):
        raise SystemExit("The pinned CKPE AVX2 build requires an AVX2-capable CPU.")
    steam = local_path("steam_game")
    backup = EDITOR_DEPLOYMENT / MO2.relative_to(ROOT)
    backup.mkdir(parents=True, exist_ok=True)
    marker = backup / "manifest.json"
    manifest = json.loads(marker.read_text()) if marker.exists() else {"files": {}}
    with tempfile.TemporaryDirectory(prefix="ck-", dir=backup) as directory:
        stage = Path(directory)
        for name in STEAM_FILES:
            shutil.copy2(steam / name, stage / name)
        for file_id, expected in CKPE.items():
            archive = (apply.find_archive(71371, file_id, "skyrimspecialedition")
                       or apply.fetch_archive(71371, file_id, "skyrimspecialedition"))
            if digest(archive) != expected:
                raise SystemExit(f"Unexpected CKPE archive hash: {archive.name}")
            extracted = stage / str(file_id)
            extracted.mkdir()
            apply.unpack({"nexus": {"mod": 71371, "file": file_id}}, extracted, False)
            for source in extracted.rglob("*"):
                if not source.is_file() or source.name in {"vortex_override_instructions.json", "CKPE.Installer.exe"}:
                    continue
                rel = source.relative_to(extracted)
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            shutil.rmtree(extracted)
        config = stage / "CreationKitPlatformExtended.toml"
        text = config.read_text(encoding="utf-8-sig")
        for key, value in FACEGEN.items():
            text = apply.pin_section(text, ("FaceGen", key), value, "toml")
        config.write_text(text, encoding="utf-8")
        custom = GAME / "CreationKitCustom.ini"
        text = custom.read_text(encoding="utf-8-sig") if custom.exists() else ""
        text = apply.pin_section(text, ("General", "bAllowMultipleMasterLoads"), 1, "ini")
        if args.adapter is not None:
            text = apply.pin_section(text, ("Display", "iAdapter"), args.adapter, "ini")
        (stage / custom.name).write_text(text, encoding="utf-8")
        ini = stage / "CreationKit.ini"
        text = apply.pin_section(ini.read_text(), ("General", "bAllowMultipleMasterLoads"), 1, "ini")
        ini.write_text(text, encoding="utf-8")
        payload = [(source.relative_to(stage).as_posix(), source) for source in stage.rglob("*") if source.is_file()]
        for rel, source in payload:
            target = GAME / rel
            previous = manifest["files"].get(rel)
            if target.exists() and digest(target) != digest(source) and previous is None:
                if target.name not in {"CreationKit.ini", "CreationKitCustom.ini", "CreationKitPrefs.ini"}:
                    raise SystemExit(f"Refusing to replace an unowned game dependency: {rel}")
            if previous is None:
                original = backup / "originals" / rel
                if target.exists():
                    original.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, original)
                manifest["files"][rel] = {"before": digest(target) if target.exists() else None,
                                          "deployed": digest(source)}
            else:
                previous["deployed"] = digest(source)
        pending = marker.with_suffix(".pending")
        pending.write_text(json.dumps(manifest, indent=2) + "\n")
        pending.replace(marker)
        for rel, source in payload:
            target = GAME / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or digest(target) != digest(source):
                shutil.copy2(source, target)
        update_executables([{"title": "Creation Kit", "binary": "{GAME}/ckpe_loader.exe",
                             "working_directory": "{GAME}", "arguments": "", "steamAppID": "1946180",
                             "hide": False}], backup, False)
        for rel, source in payload:
            if digest(GAME / rel) != digest(source):
                raise SystemExit(f"Editor deployment mismatch: {rel}")
        print(f"Deployed and verified {len(payload)} editor files; FaceGen tint 2048, NIF/DDS on, TGA/auto off.")
        print(f"Author-only file manifest: {marker.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
