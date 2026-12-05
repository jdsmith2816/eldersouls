"""Stage the private Debug Menu harness and control its drawing through DevBench."""
from __future__ import annotations

import argparse
import configparser
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, local_path  # noqa: E402
from devbench_rows import call  # noqa: E402

OUT = ROOT / ".scratch/debug-menu"


def write_settings(data: Path, *, navmesh: bool = False, collision: bool = False, boxes: bool = False) -> Path:
    """Set first-open defaults in the dev game's MCM override, keeping unrelated values."""
    path = data / "MCM/Settings/DebugMenu.ini"
    ini = configparser.ConfigParser(interpolation=None)
    ini.optionxform = str
    if path.is_file():
        ini.read(path, encoding="utf-8-sig")
    if not ini.has_section("Main"):
        ini.add_section("Main")
    ini["Main"].update({
        "bModActive": "1", "bShowNavmeshOnMenuOpen": str(int(navmesh)), "uNavmeshDisplayMode": "0",
        "bShowNavmeshTrianglesOnMenuOpen": "1", "bShowNavmeshCoverOnMenuOpen": "0",
        "bShowBoxesOnMenuOpen": str(int(boxes)), "bShowOcclusionOnMenuOpen": "0",
        "bShowCollisionMarkersOnMenuOpen": str(int(boxes)), "bShowCollisionsOnMenuOpen": str(int(collision)),
        "uCollisionDisplayMode": "1", "bShowCoordinatesOnMenuOpen": "0", "bShowCrosshair": "0",
        "bShowCellBorderOnMenuOpen": "0", "bShowMarkersOnMenuOpen": "0",
    })
    stream = io.StringIO()
    ini.write(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stream.getvalue(), encoding="utf-8")
    return path


def invoke(function: str, args: list, port: int):
    return call("papyrus", {"action": "call", "script": "DebugMenuHarness", "function": function, "args": args},
                OUT, function, port=port)


def navmesh(on: bool, *, port: int, runtime: bool = True, radius: float = 2500):
    return invoke("SetNavmesh", [on, runtime, float(radius)], port)


def boxes(on: bool, *, port: int, occlusion: bool = False, markers: bool = True, radius: float = 2500):
    return invoke("SetBoxes", [on, occlusion, markers, float(radius)], port)


def collision(on: bool, *, port: int, refs: list[str] | None = None, in_range: bool = False, radius: float = 2500):
    if on and refs is not None:
        ids = [int(ref, 0) for ref in refs]
        return invoke("SetCollisionRefs", [[value if value < 0x80000000 else value - 0x100000000 for value in ids]], port)
    return invoke("SetCollisions", [on, in_range, float(radius)], port)


def cell_borders(on: bool, *, port: int, walls: bool = False, quads: bool = False):
    return invoke("SetCellBorders", [on, walls, quads], port)


def off(*, port: int):
    return invoke("DisableAll", [], port)


def stage(fork: Path, dll: Path | None = None) -> Path:
    """Copy a built private fork and compile its native declarations into the dev-only overlay."""
    fork = fork.resolve()
    dll = dll or fork / "build/DebugMenu.dll"
    source = fork / "papyrus/DebugMenuHarness.psc"
    target = OUT / "harness"
    scripts = target / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    imports = [source.parent, MO2 / "mods/SKSE Scripts (1.6.1170)/Scripts/Source",
               ROOT / ".scratch/stock-1170/Data/Source/Scripts"]
    subprocess.run([str(compiler), str(source), "-optimize", "-i=" + ";".join(map(str, imports)),
                    "-o=" + str(scripts), "-f=" + str(ROOT / "tools/fix/rom/Classic.flg")], check=True)
    native = target / "SKSE/Plugins/DebugMenu.dll"
    native.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dll, native)
    if dll.with_suffix(".pdb").is_file():
        shutil.copyfile(dll.with_suffix(".pdb"), native.with_suffix(".pdb"))
    write_settings(target)
    receipt = {"upstream": "https://github.com/Sp0derm0n/DebugMod",
               "fork": "https://github.com/jdsmith2816/DebugMod",
               "dll_sha256": hashlib.sha256(native.read_bytes()).hexdigest(),
               "pex_sha256": hashlib.sha256((scripts / "DebugMenuHarness.pex").read_bytes()).hexdigest()}
    source_files = [fork / name for name in ("CMakeLists.txt", "vcpkg.json")]
    source_files += [path for folder in ("src", "cmake", "papyrus") for path in (fork / folder).rglob("*") if path.is_file()]
    receipt["source_sha256"] = {path.relative_to(fork).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                for path in sorted(source_files)}
    (OUT / "build.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    staging = sub.add_parser("stage", help="stage an already-built private fork for apply.py")
    staging.add_argument("--fork", type=Path, required=True)
    staging.add_argument("--dll", type=Path)
    settings = sub.add_parser("settings", help="write first-open defaults before opening the viewer")
    settings.add_argument("--data", type=Path, required=True)
    for name in ("navmesh", "collision", "boxes"):
        settings.add_argument("--" + name, action="store_true")
    for name in ("navmesh", "collision", "boxes", "cell-borders", "off"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--port", type=int, required=True, help="DevBench port of the claimed dev lane")
        if name != "off":
            cmd.add_argument("state", choices=("on", "off"))
        if name in ("navmesh", "collision", "boxes"):
            cmd.add_argument("--radius", type=float, default=2500)
        if name == "navmesh":
            cmd.add_argument("--ck", action="store_true", help="draw CK navmesh instead of runtime navcut geometry")
        if name == "collision":
            group = cmd.add_mutually_exclusive_group()
            group.add_argument("--ref", action="append", help="loaded reference FormID; repeat for selected geometry")
            group.add_argument("--in-range", action="store_true")
        if name == "boxes":
            cmd.add_argument("--occlusion", action="store_true")
        if name == "cell-borders":
            cmd.add_argument("--walls", action="store_true")
            cmd.add_argument("--quads", action="store_true")
    args = parser.parse_args()
    if args.command == "stage":
        print(stage(args.fork, args.dll))
    elif args.command == "settings":
        print(write_settings(args.data, navmesh=args.navmesh, collision=args.collision, boxes=args.boxes))
    elif args.command == "off":
        print(json.dumps(off(port=args.port)))
    else:
        on = args.state == "on"
        if args.command == "navmesh":
            result = navmesh(on, port=args.port, runtime=not args.ck, radius=args.radius)
        elif args.command == "collision":
            result = collision(on, port=args.port, refs=args.ref, in_range=args.in_range, radius=args.radius)
        elif args.command == "boxes":
            result = boxes(on, port=args.port, occlusion=args.occlusion, radius=args.radius)
        else:
            result = cell_borders(on, port=args.port, walls=args.walls, quads=args.quads)
        print(json.dumps(result))


if __name__ == "__main__":
    main()
