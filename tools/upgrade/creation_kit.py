"""Deploy the Steam Creation Kit and pinned CKPE into a closed authoring lane.

The deployment stays installed: stock_game.py assemble keeps it and compile.py never ships it.
Windows keeps the editor's GPU preference under its absolute path; lane.py moves it when an instance moves.
"""
from __future__ import annotations

import argparse
from collections.abc import MutableMapping
import ctypes
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
import winreg

import apply
from game_guard import refuse_under_tests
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
GPU_PREFERENCES = r"Software\Microsoft\DirectX\UserGpuPreferences"


class UserGpuPreferences(MutableMapping):
    """Windows' per-executable DirectX settings (HKCU), keyed by absolute path, such as "GpuPreference=1;"."""

    def __init__(self):
        refuse_under_tests("a write to the user's DirectX GPU preferences")
        self.key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, GPU_PREFERENCES, 0,
                                      winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE)

    def __getitem__(self, name: str) -> str:
        try:
            return winreg.QueryValueEx(self.key, name)[0]
        except FileNotFoundError:
            raise KeyError(name) from None

    def __setitem__(self, name: str, value: str) -> None:
        winreg.SetValueEx(self.key, name, 0, winreg.REG_SZ, value)

    def __delitem__(self, name: str) -> None:
        try:
            winreg.DeleteValue(self.key, name)
        except FileNotFoundError:
            raise KeyError(name) from None

    def __iter__(self):
        count = winreg.QueryInfoKey(self.key)[1]
        return iter([winreg.EnumValue(self.key, index)[0] for index in range(count)])

    def __len__(self) -> int:
        return winreg.QueryInfoKey(self.key)[1]


def set_gpu_preference(exe: Path, preference: int, preferences: MutableMapping[str, str] | None = None) -> None:
    """Pin `exe`'s GPU (0 Windows decides, 1 power saving, 2 high performance), keeping its other DirectX settings."""
    preferences = UserGpuPreferences() if preferences is None else preferences
    settings = [item for item in preferences.get(str(exe), "").split(";")
                if item and not item.startswith("GpuPreference=")]
    preferences[str(exe)] = ";".join([f"GpuPreference={preference}", *settings]) + ";"


def move_gpu_preferences(moves: dict[Path, Path], preferences: MutableMapping[str, str] | None = None) -> list[str]:
    """Re-key every preference for an executable inside a moved folder to its new path; `moves` maps each old folder
    to its new one, all applied at once, so a swap is {a: b, b: a}. Returns the new value names."""
    preferences = UserGpuPreferences() if preferences is None else preferences
    renamed = {}
    for name in list(preferences):
        for old, new in moves.items():
            path = Path(name)
            if path.is_absolute() and path.is_relative_to(old):
                renamed[name] = str(new / path.relative_to(old))
                break
    values = {name: preferences[name] for name in renamed}
    for name in renamed:
        del preferences[name]
    for name, value in values.items():
        preferences[renamed[name]] = value
    return sorted(renamed.values())


def move_editor_deployments(moves: dict[Path, Path]) -> None:
    """Move each instance's deployment record and original files together, including both sides of a swap."""
    records = {EDITOR_DEPLOYMENT / old.relative_to(ROOT): EDITOR_DEPLOYMENT / new.relative_to(ROOT)
               for old, new in moves.items()}
    if not any(source.exists() for source in records):
        return
    for destination in records.values():
        if destination.exists() and destination not in records:
            raise ValueError(f"Editor deployment record already exists: {destination}")
    # Keep staged records on an I/O failure rather than removing the only copy of original files.
    stage = Path(tempfile.mkdtemp(prefix=".move-", dir=EDITOR_DEPLOYMENT))
    pending = []
    for index, (source, destination) in enumerate(records.items()):
        if source.exists():
            held = stage / str(index)
            source.rename(held)
            pending.append((held, destination))
    for held, destination in pending:
        destination.parent.mkdir(parents=True, exist_ok=True)
        held.rename(destination)
    stage.rmdir()


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=int, help="Pin the authoring editor's DXGI adapter index")
    parser.add_argument("--gpu-preference", type=int, choices=(0, 1, 2),
                        help="Pin CreationKit.exe's Windows GPU preference (0 Windows decides, 1 power saving, "
                             "2 high performance); lane.py rename and swap carry it to the instance's new path")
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
        if args.gpu_preference is not None:
            set_gpu_preference(GAME / "CreationKit.exe", args.gpu_preference)
            print(f"CreationKit.exe GPU preference: {args.gpu_preference}")


if __name__ == "__main__":
    main()
