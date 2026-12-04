"""Build the approved Monsters Merged fixes without writing to an installed instance."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT / "tools/fix"))
sys.path.insert(0, str(ROOT / "plugins/elder-souls-death/tools"))
sys.path.insert(0, str(ROOT / "tools/recreate/es-ui"))
from paths import MO2, local_path
from groupb import providers
from build_script_overrides import apply_patch
from wjlib import BsaReader
from nif import patch_textures
from deterministic_pex import normalize

from records import BACKUPS, build as build_records, pristine


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked(data: bytes, expected: str, label: str) -> bytes:
    actual = digest(data)
    if actual != expected:
        raise ValueError(f"Pinned input changed: {label}; expected {expected}, found {actual}")
    return data


def source_bytes(lane: Path, source: str) -> bytes:
    path, *member = source.split("::", 1)
    relative = Path(path.replace("\\", "/"))
    if relative.parts[0] != "MO2":
        raise ValueError(f"Expected an instance-relative source: {source}")
    path = lane.joinpath(*relative.parts[1:])
    if not member:
        return path.read_bytes()
    reader = BsaReader(path)
    try:
        return reader.read(member[0])
    finally:
        reader.close()


def run(command: list, log: Path) -> None:
    result = subprocess.run([str(arg) for arg in command], cwd=ROOT, capture_output=True, text=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}); see {log}\n{result.stdout}{result.stderr}")


def normalized_pex(data: bytes, name: str) -> bytes:
    if data[:8] != bytes.fromhex("fa57c0de03020001"):
        raise ValueError("Expected Skyrim PEX 3.2")
    cursor = 16
    for _ in range(3):
        size = struct.unpack_from(">H", data, cursor)[0]
        cursor += 2 + size
    tail = data[cursor:]
    source = (name + ".psc").encode()
    return normalize(data[:8] + bytes(8) + struct.pack(">H", len(source)) + source + bytes(4) + tail)


def scripts(lane: Path, work: Path, output: Path, pins: dict) -> dict:
    tool = local_path("papyrus_export")
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    checked(tool.read_bytes(), pins["export_tool_sha256"], "Papyrus export tool")
    checked(compiler.read_bytes(), pins["compiler_sha256"], "Creation Kit compiler")
    exports, sources = work / "exports", work / "source"
    if sources.exists():
        shutil.rmtree(sources)
    for directory in [exports, sources, work / "pex-input", output / "Scripts"]:
        directory.mkdir(parents=True, exist_ok=True)
    result = {}
    for pin in pins["scripts"]:
        name = pin["name"]
        pex = checked(source_bytes(lane, pin["provider"]), pin["pex_sha256"], pin["provider"])
        path = work / "pex-input" / (name + ".pex")
        path.write_bytes(pex)
        exported = exports / (name + ".psc")
        exported.unlink(missing_ok=True)
        run([tool, path, "--psc", exports, "--no-debug-line"], work / "logs" / (name + "-export.log"))
        raw = checked(exported.read_bytes(), pin["export_sha256"], name + " exported source")
        original = raw.decode("utf-8-sig").replace("\r\n", "\n")
        patched = apply_patch(original, (HERE / "patches" / (name + ".patch")).read_text())
        (sources / (name + ".psc")).write_text(patched, encoding="utf-8", newline="\n")
    for source in (HERE / "scripts").glob("*.psc"):
        shutil.copyfile(source, sources / source.name)
    declarations = ROOT / ".scratch/stock-1170/Data/Source/Scripts"
    if not (declarations / "Actor.psc").is_file():
        raise FileNotFoundError(f"Prepare the Creation Kit script declarations at {declarations}")
    include = f"{sources};{declarations}"
    for path in sorted(sources.glob("*.psc")):
        run([compiler, path, "-optimize", f"-i={include}", f"-o={output / 'Scripts'}",
             f"-f={ROOT / 'tools/fix/rom/Classic.flg'}"], work / "logs" / (path.stem + "-compile.log"))
        compiled = output / "Scripts" / (path.stem + ".pex")
        compiled.write_bytes(normalized_pex(compiled.read_bytes(), path.stem))
        result[path.stem] = {"source_sha256": digest(path.read_bytes()), "pex_sha256": digest(compiled.read_bytes())}
    return result


def assets(lane: Path, output: Path, pins: dict) -> None:
    for pin in pins["assets"]:
        raw = checked(source_bytes(lane, pin["source"]), pin["sha256"], pin["source"])
        target = output / pin["output"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    corrections = json.loads((HERE / "asset-corrections.json").read_text())
    for row in corrections["record_patches"]:
        provider = row["target_provider"]
        checked(source_bytes(lane, provider["path"]), provider["sha256"], provider["path"])
    for row in corrections["mesh_patches"]:
        provider = row["provider"]
        source = provider["file"] + ("::" + provider["member"] if provider["member"] else "")
        raw = checked(source_bytes(lane, source), row["input_sha256"], source)
        for change in row["changes"]:
            texture = change["texture_provider"]
            checked(source_bytes(lane, texture["path"]), texture["sha256"], texture["path"])
        target = output / row["mesh"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(patch_textures(raw, row["changes"]))
    for row in json.loads((HERE / "audio.json").read_text())["changes"]:
        for file in row["files"]:
            checked(source_bytes(lane, file["source"]), file["sha256"], file["source"])
    for row in json.loads((HERE / "restorations.json").read_text()):
        source = ROOT / ".scratch/monsters-fix/restorations" / str(row["file_id"]) / "dist" / row["data_path"]
        raw = checked(source.read_bytes(), row["sha256"], row["data_path"])
        target = output / row["data_path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)


def hashes(output: Path) -> dict:
    return {path.relative_to(output).as_posix(): digest(path.read_bytes())
            for path in sorted(output.rglob("*")) if path.is_file()}


def build(lane: Path, work: Path) -> dict:
    pins = json.loads((HERE / "inputs.json").read_text())
    output = work / "staging"
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    pinned = {name.casefold(): expected for name, expected in pins["plugins"].items()}
    active = [pristine(path, pinned[path.name.casefold()], ROOT / BACKUPS) if path.name.casefold() in pinned else path
              for path in providers(lane)]
    record_report = build_records(lane, work, active, run, ROOT, HERE)
    script_report = scripts(lane, work, output, pins)
    assets(lane, output, pins)
    optional = output / "optional/Monsters Merged - Fixes.esp"
    optional.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(work / "merge-input" / optional.name, optional)
    published = work / "dist"
    if published.exists():
        shutil.rmtree(published)
    output.replace(published)
    return {"files": hashes(published), "scripts": script_report, "records": record_report,
            "record_outputs": {row["target"]: row["after"] for row in record_report["install"]},
            "referenceAudit": record_report["referenceAudit"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=MO2)
    parser.add_argument("--work", type=Path, default=ROOT / ".scratch/monsters-fix/build")
    parser.add_argument("--verify", action="store_true", help="Rebuild independently and require byte-identical outputs")
    args = parser.parse_args()
    work = args.work.resolve()
    if not work.is_relative_to(ROOT / ".scratch"):
        parser.error("--work must be under .scratch")
    work.mkdir(parents=True, exist_ok=True)
    report = build(args.lane.resolve(), work)
    if args.verify:
        rerun = build(args.lane.resolve(), work / "rerun")
        if report["files"] != rerun["files"] or report["record_outputs"] != rerun["record_outputs"]:
            raise ValueError("Rebuilt artifacts differ")
        report["deterministic"] = True
    (work / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Built {len(report['files'])} files at {work / 'dist'}; no instance files changed")


if __name__ == "__main__":
    main()
