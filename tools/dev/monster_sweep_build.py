"""Compile the sweep's event observer and generate its dev-only quest in .scratch."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.reconstruct.paths import MAIN, local_path
from tools.recreate.death.scan.inventory import vmad, walk
from tools.reconstruct.esp_edit import Record

NAME = "ESMonsterSweep.esp"
QUEST = 0x01000800
SOURCES = Path(__file__).with_name("monster_sweep_scripts")


def wide(text):
    raw = text.encode("cp1252")
    return struct.pack("<H", len(raw)) + raw


def script(name):
    return wide(name) + struct.pack("<BH", 0, 0)


def sub(tag, value):
    return tag.encode() + struct.pack("<H", len(value)) + value


def record(kind, fid, body, flags=0):
    return kind.encode() + struct.pack("<IIIIHH", len(body), flags, fid, 0, 44, 0) + body


def fixture_plugin():
    header = record("TES4", 0, sub("HEDR", struct.pack("<fII", 1.7, 1, 0x801)) +
                    sub("CNAM", b"Elder Souls dev-only monster sweep\0") + sub("MAST", b"Skyrim.esm\0") +
                    sub("DATA", bytes(8)), 0x200)
    adapter = struct.pack("<HHH", 5, 2, 1) + script("ESMonsterSweep") + struct.pack("<BHHH", 2, 0, 0, 7)
    for index in range(7):
        adapter += struct.pack("<HhIHHH", 0, index, QUEST, 5, 2, 1)
        adapter += script("ESMonsterSweepPlayer" if index == 0 else "ESMonsterSweepActor")
    body = sub("EDID", b"ESMonsterSweepQuest\0") + sub("VMAD", adapter) + sub("DNAM", bytes(12)) + sub("ANAM", struct.pack("<I", 7))
    for index in range(7):
        body += sub("ALST", struct.pack("<I", index)) + sub("ALID", f"Sweep{index}".encode() + b"\0")
        body += sub("FNAM", struct.pack("<I", 1 if index == 0 else 2))
        if index == 0:
            body += sub("ALFR", struct.pack("<I", 0x14))
        body += sub("VTCK", bytes(4)) + sub("ALED", b"")
    quest = record("QUST", QUEST, body)
    group = b"GRUP" + struct.pack("<I4siHHHH", len(quest) + 24, b"QUST", 0, 0, 0, 0, 0) + quest
    return header + group


def build(out: Path):
    data = out / "Data"
    compiled = data / "Scripts"
    compiled.mkdir(parents=True, exist_ok=True)
    declarations = [SOURCES, MAIN / "mods/SKSE Scripts (1.6.1170)/Scripts/Source", ROOT / ".scratch/stock-1170/Data/Source/Scripts"]
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    if not compiler.is_file():
        raise FileNotFoundError(compiler)
    hashes = {}
    for source in sorted(SOURCES.glob("*.psc")):
        command = [str(compiler), str(source), "-optimize", "-i=" + ";".join(map(str, declarations)),
                   "-o=" + str(compiled), "-f=" + str(ROOT / "tools/fix/rom/Classic.flg")]
        process = subprocess.run(command, capture_output=True, text=True, cwd=out)
        (out / (source.stem + ".log")).write_text(process.stdout + process.stderr, encoding="utf-8")
        if process.returncode or "warning:" in (process.stdout + process.stderr).casefold():
            raise RuntimeError(process.stdout + process.stderr)
        hashes[source.name] = hashlib.sha256(source.read_bytes()).hexdigest()
        hashes["Data/Scripts/" + source.stem + ".pex"] = hashlib.sha256((compiled / (source.stem + ".pex")).read_bytes()).hexdigest()
    plugin = data / NAME
    plugin.write_bytes(fixture_plugin())
    parsed = [Record(raw) for tag, raw, _, _ in walk(plugin.read_bytes()) if tag == b"QUST"]
    bindings = vmad(parsed[0].get(b"VMAD"), lambda value: f"{value:08X}", quest=True)
    if len(bindings) != 8:
        raise ValueError("Observer must have one quest script and seven alias scripts")
    hashes["Data/" + NAME] = hashlib.sha256(plugin.read_bytes()).hexdigest()
    (out / "build.json").write_text(json.dumps(dict(hashes=hashes, aliases=7, quest=f"{NAME}:000800", vmad=bindings), indent=2), encoding="utf-8")
    return out / "build.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/monster-sweep/observer")
    args = parser.parse_args()
    print(build(args.out.resolve()))


if __name__ == "__main__":
    main()
