"""Capture terrain comparisons in an already running, claimed Classic game slot.

Run once without the staged plugin (--phase before), then in a separate session
with it enabled (--phase after). This runner never launches a game or edits MO2.
Without --execute it prints the planned calls and does not contact DevBench.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
from devbench_rows import PORT, call, capture_args, require_slot, retain
from lane import devbench_port

PLUGIN = "Elder Souls - Landscape Fixes.esp"
FLAT_LANE = ROOT / "lanes/flat"


def camera_pose(view: dict) -> dict:
    x,y,ground = view["position"]
    camera = view.get("camera", {"position":[x,y-384,ground+192],"pitch_degrees":18,"yaw_degrees":0})
    x,y,z = camera["position"]
    return {"x":x,"y":y,"z":z,"pitch":math.radians(camera["pitch_degrees"]),
            "yaw":math.radians(camera["yaw_degrees"]) if camera["yaw_degrees"] else 0}


def commands(view: dict) -> list[tuple[str, dict]]:
    x, y, ground = view["position"]
    return [
        ("camera", {"action": "freecam", "on": False}),
        ("console", {"command": view["cow"], "capture": True}),
        ("wait", {"until": "playerLoaded", "timeoutMs": 25000}),
        ("console", {"command": "set gamehour to 12", "capture": True}),
        ("console", {"command": "fw 0000081A", "capture": True}),
        ("wait", {"until": "noBlockingMenu", "timeoutMs": 25000}),
        ("console", {"command": f"player.setpos x {x}", "capture": True}),
        ("console", {"command": f"player.setpos y {y}", "capture": True}),
        ("console", {"command": f"player.setpos z {ground + 128}", "capture": True}),
        ("camera", {"action": "freecam", "on": True}),
        ("camera", {"action": "drive", **camera_pose(view)}),
        ("wait", {"ms": 2000}),
        ("camera", {"action": "get"}),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Prepare a fresh disposable session with tgm, tdetect and tcai before execution. These commands toggle state; do not repeat them blindly.")
    parser.add_argument("--plan", type=Path, default=ROOT / ".scratch/landscape-gaps/screenshots.json")
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--who", default="LandscapeFix")
    parser.add_argument("--port", type=int, help=f"DevBench port (default {PORT}, or the flat lane's)")
    parser.add_argument("--flat", action="store_true", help="the game runs from lanes/flat without MO2 (lane.py launch flat --flat)")
    parser.add_argument("--native", action=argparse.BooleanOptionalAction, default=True, help="Use native capture by default; --no-native requires a registered capture provider")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/landscape-gaps/screenshots")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to((ROOT / ".scratch").resolve()):
        parser.error("Screenshot evidence must remain under .scratch")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    batch = [{"view": view, "calls": commands(view)} for view in plan["views"]]
    if not args.execute:
        print(json.dumps({"phase": args.phase, "execute": False, "batch": batch}, indent=2))
        return
    fingerprint = hashlib.sha256(json.dumps(batch, sort_keys=True).encode()).hexdigest()
    if args.phase == "after":
        before = json.loads((out / "before/manifest.json").read_text(encoding="utf-8"))
        if before["plan_sha256"] != fingerprint or not before["complete"]:
            raise ValueError("The before capture must complete with the identical camera plan")
    args.port = args.port or (devbench_port(FLAT_LANE) if args.flat else PORT)
    if args.flat:
        require_slot(args.who, FLAT_LANE)
    else:
        require_slot(args.who)
    folder = out / args.phase
    if folder.exists():
        raise FileExistsError(f"Refusing to mix comparison sessions in {folder}")
    folder.mkdir(parents=True)

    def invoke(tool, params, label):
        result = call(tool, params, folder, label, port=args.port)
        if result.get("ok") is False or result.get("error") or result.get("completed") is False:
            raise RuntimeError(f"{label}: {result}")
        return result

    mods = invoke("inspect", {"kind": "mods"}, "loaded-mods")
    present = PLUGIN.casefold() in json.dumps(mods).casefold()
    if present != (args.phase == "after"):
        raise RuntimeError(f"The {args.phase} session has the wrong terrain-plugin state: {mods}")
    completed = []
    manifest = {"phase": args.phase, "plan_sha256": fingerprint, "complete": False, "captured": completed}
    try:
        for item in batch:
            view = item["view"]
            for index, (tool, params) in enumerate(item["calls"]):
                result = invoke(tool, params, f"{view['name']}-{index}")
            pose = camera_pose(view)
            expected = (pose["x"],pose["y"],pose["z"])
            actual = tuple(result.get(key) for key in ("camX", "camY", "camZ"))
            if not result.get("freeCam") or any(v is None or abs(v - wanted) > 1 for v, wanted in zip(actual, expected)):
                raise RuntimeError(f"Camera did not reach {expected}: {result}")
            for name,key in (("pitch","camPitch"),("yaw","camYaw")):
                angle = result.get(key)
                if angle is None or not math.isfinite(angle) or abs(math.remainder(angle-pose[name],2*math.pi)) > .01:
                    raise RuntimeError(f"Camera angles did not settle: {result}")
            scene = invoke("inspect", {"kind": "scene"}, view["name"] + "-scene")
            if view["world"].casefold() not in json.dumps(scene).casefold():
                raise RuntimeError(f"The teleport has not reached {view['world']}: {scene}")
            image = invoke("capture", capture_args(view["name"], folder, args.native), view["name"])
            retain(image, folder)
            completed.append(view["name"])
            (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            invoke("inspect", {"kind": "scene"}, view["name"] + "-scene")
    finally:
        invoke("camera", {"action": "freecam", "on": False}, "restore-camera")
    manifest["complete"] = len(completed) == len(batch)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
