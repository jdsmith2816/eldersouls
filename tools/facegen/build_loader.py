"""Run the pinned NPCs Face Data Synthesis patcher against Classic's winning plugins.

The isolated physical input view permits unattended execution without WPF input.
The runtime Synthesis.esp and the game's physical Data folder are never outputs.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "upgrade"))
import apply
from paths import GAME, MO2, ORIGINAL, ROOT, SEVENZIP
from prepare import REVISION
from wjlib import BsaReader

VANILLA = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
URL = f"https://api.github.com/repos/gabriel-andreescu/Synth-NPCs-Face-Data/zipball/{REVISION}"
SOURCE_HASH = "830cca66348750fd52a94a76f1e499616af40d4b99eeaa3dc0e25a94ceda7fa5"


def main() -> None:
    if MO2 == ORIGINAL:
        raise SystemExit("The 1.5.3 reference lanes/original is read-only; select the Classic instance.")
    state = ROOT / ".scratch" / "facegen"
    data = state / "input-data"
    data.mkdir(parents=True, exist_ok=True)
    profile = MO2 / "profiles" / "1. Elder Souls"
    mods = [line[1:] for line in (profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("+")]
    roots = [MO2 / "overwrite", *[MO2 / "mods" / name for name in mods], GAME / "Data"]
    names = list(dict.fromkeys(VANILLA + [line[1:] for line in (profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
                                        if line.startswith("*")]))
    names = [name for name in names if not name.startswith("Elder Souls - FaceGen")]
    inputs = []
    for name in names:
        source = next((root / name for root in roots if (root / name).is_file()), None)
        if source is None:
            raise SystemExit(f"No winning provider for {name}")
        target = data / name
        if target.exists() and not os.path.samefile(target, source):
            target.unlink()
        if not target.exists():
            os.link(source, target)
        inputs.append({"plugin": name, "provider": str(source.relative_to(ROOT)),
                       "sha256": hashlib.sha256(source.read_bytes()).hexdigest()})
    archive_winners = {}
    for root in reversed(roots):
        for archive_path in root.glob("*.bsa"):
            archive_winners[archive_path.name.casefold()] = archive_path
    archives = [p for name, p in archive_winners.items() if name.startswith("skyrim - ")]
    for name in names:
        stem = Path(name).stem.casefold()
        archives += [p for key, p in archive_winners.items()
                     if key == stem + ".bsa" or key.startswith(stem + " - ")]
    string_count = 0
    for archive_path in dict.fromkeys(archives):
        archive_reader = BsaReader(archive_path)
        try:
            for member in archive_reader.files:
                if not member.startswith("strings\\") or not member.endswith((".strings", ".dlstrings", ".ilstrings")):
                    continue
                target = data / member.replace("\\", "/")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive_reader.read(member))
                string_count += 1
        finally:
            archive_reader.close()
    print(f"Staged {string_count} archived string tables before loose winners.")
    # Localized names are read lazily; retain the selected lane's loose string winners.
    for root in reversed(roots):
        strings = root / "strings"
        if strings.is_dir():
            shutil.copytree(strings, data / "strings", dirs_exist_ok=True)
    order = state / "generation-loadorder.txt"
    order.write_text("\n".join("*" + name for name in names) + "\n", encoding="utf-8")
    (state / "input-plugins.json").write_text(json.dumps(inputs, indent=2) + "\n")
    archive = apply.fetch_http_archive(URL, SOURCE_HASH, filename=f"NPCs-Face-Data-{REVISION[:8]}.zip")
    source_root = MO2 / "tools" / "Synthesis" / "FaceGenPatcher"
    project = next(source_root.glob("*/SynthNPCsWithFaces/SynthNPCsWithFaces.csproj"), None)
    if project is None:
        source_root.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(SEVENZIP), "x", "-y", f"-o{source_root}", str(archive)], check=True, capture_output=True)
        project = next(source_root.glob("*/SynthNPCsWithFaces/SynthNPCsWithFaces.csproj"))
    runtime = MO2 / "mods" / "Elder Souls - Patches" / "Synthesis.esp"
    before = hashlib.sha256(runtime.read_bytes()).hexdigest()
    output = state / "loader" / "SynthNPCsWithFaces.esp"
    output.parent.mkdir(parents=True, exist_ok=True)
    with (state / "loader-build.log").open("w", encoding="utf-8") as log:
        subprocess.run(["dotnet", "build", str(project), "-c", "Release"], stdout=log, stderr=subprocess.STDOUT, check=True)
        executable = project.parent / "bin" / "Release" / "net6.0-windows7.0" / "SynthNPCsWithFaces.exe"
        subprocess.run([str(executable), "run-patcher", "--OutputPath", str(output), "--GameRelease", "SkyrimSE",
                        "--DataFolderPath", str(data), "--LoadOrderFilePath", str(order),
                        "--ModKey", "SynthNPCsWithFaces.esp"],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != before:
        raise SystemExit("Runtime Synthesis.esp changed during generation.")
    print(f"Synthesis loader: {output.relative_to(ROOT)} ({output.stat().st_size} bytes)")
    print(f"Input plugins: {len(inputs)}; runtime Synthesis.esp unchanged.")


if __name__ == "__main__":
    main()
