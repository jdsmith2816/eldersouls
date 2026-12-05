"""Compile pinned Serana repairs as loose General Patch script overrides."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT / "plugins/elder-souls-death/tools"))
sys.path.insert(0, str(ROOT / "tools/recreate/es-ui"))
from build_script_overrides import apply_patch
from deterministic_pex import normalize
from paths import local_path
from wjlib import BsaReader


def checked(data: bytes, expected: str, label: str) -> bytes:
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Pinned Serana input changed: {label}")
    return data


def run(command: list, log: Path) -> None:
    result = subprocess.run([str(arg) for arg in command], capture_output=True, text=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Command failed; see {log}\n{result.stdout}{result.stderr}")


def export_source(pin: dict, archives: dict[str, Path], tool: Path, directory: Path) -> bytes:
    name = pin.get("source_name", pin["name"])
    exports = directory / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    reader = BsaReader(archives[pin["archive"]])
    try:
        pex = checked(reader.read(pin["member"]), pin["pex_sha256"], pin["member"])
    finally:
        reader.close()
    compiled_input = directory / (name + ".pex")
    compiled_input.write_bytes(pex)
    exported = exports / (name + ".psc")
    exported.unlink(missing_ok=True)
    run([tool, compiled_input, "--psc", exports, "--no-debug-line"], directory / "export.log")
    return checked(exported.read_bytes(), pin["export_sha256"], name + " exported source")


def build_scripts(archives: dict[str, Path], work: Path, output: Path) -> dict:
    """Patch CK imports only for type checking; never compile or ship those dependencies."""
    pins = json.loads((HERE / "inputs.json").read_text())
    tool = local_path("papyrus_export")
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    checked(tool.read_bytes(), pins["export_tool_sha256"], "Papyrus export tool")
    checked(compiler.read_bytes(), pins["compiler_sha256"], "Creation Kit compiler")
    declarations = ROOT / ".scratch/stock-1170/Data/Source/Scripts"
    if not (declarations / "Actor.psc").is_file():
        raise FileNotFoundError(f"Prepare the Creation Kit script declarations at {declarations}")
    imports = work / "declarations"
    imports.mkdir(parents=True, exist_ok=True)
    for pin in pins["declarations"]:
        name = pin["name"]
        if "archive" in pin:
            raw = export_source(pin, archives, tool, work / name)
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
        else:
            raw = checked((declarations / (name + ".psc")).read_bytes(), pin["sha256"], name)
            original = raw.decode("utf-8-sig").replace("\r\n", "\n")
            text = apply_patch(original, (HERE / "patches" / (name + ".declaration.patch")).read_text())
        (imports / (name + ".psc")).write_text(text, encoding="utf-8", newline="\n")
    scripts = output / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    results = {}
    for pin in pins["scripts"]:
        name = pin["name"]
        directory = work / name
        source = directory / "source"
        source.mkdir(parents=True, exist_ok=True)
        raw = export_source(pin, archives, tool, directory)
        original = raw.decode("utf-8-sig").replace("\r\n", "\n")
        patched = apply_patch(original, (HERE / "patches" / (name + ".patch")).read_text())
        path = source / (name + ".psc")
        path.write_text(patched, encoding="utf-8", newline="\n")
        run([compiler, path, "-optimize", f"-i={source};{imports};{declarations}", f"-o={scripts}",
             f"-f={ROOT / 'tools/fix/rom/Classic.flg'}"], directory / "compile.log")
        compiled = scripts / (name + ".pex")
        data = compiled.read_bytes()
        cursor = 16
        for _ in range(3):
            cursor += 2 + struct.unpack_from(">H", data, cursor)[0]
        filename = (name + ".psc").encode()
        data = data[:8] + bytes(8) + struct.pack(">H", len(filename)) + filename + bytes(4) + data[cursor:]
        compiled.write_bytes(normalize(data))
        results[name] = {"source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                         "pex_sha256": hashlib.sha256(compiled.read_bytes()).hexdigest(),
                         "output": "Scripts/" + compiled.name}
    return results
