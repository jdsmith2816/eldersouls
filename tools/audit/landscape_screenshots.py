"""Capture terrain comparisons in an already running, claimed Classic game slot.

Run once without the staged plugin (--phase before), then in a separate session
with it enabled (--phase after). This runner never launches a game or edits MO2.
Without --execute it prints the planned calls and does not contact DevBench.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
from devbench_rows import call, capture_args, require_slot, retain

PLUGIN = "Elder Souls - Landscape Fixes.esp"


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
        ("camera", {"action": "drive", "x": x, "y": y - 384,
                    "z": ground + 192, "pitch": math.radians(18), "yaw": 0}),
        ("camera", {"action": "get"}),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=ROOT / ".scratch/landscape-fix/screenshots.json")
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--who", default="LandscapeFix")
    parser.add_argument("--port", type=int, default=8921)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/landscape-fix/screenshots")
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
    try:
        for item in batch:
            view = item["view"]
            for index, (tool, params) in enumerate(item["calls"]):
                result = invoke(tool, params, f"{view['name']}-{index}")
            x, y, ground = view["position"]
            expected = (x, y - 384, ground + 192)
            actual = tuple(result.get(key) for key in ("camX", "camY", "camZ"))
            if not result.get("freeCam") or any(v is None or abs(v - wanted) > 1 for v, wanted in zip(actual, expected)):
                raise RuntimeError(f"Camera did not reach {expected}: {result}")
            # Permit the renderer and texture streaming to settle at the verified pose.
            invoke("wait", {"ms": 2000}, "render-settle")
            if abs(result.get("camPitch", float("inf")) - math.radians(18)) > .01 or abs(result.get("camYaw", float("inf"))) > .01:
                raise RuntimeError(f"Camera angles did not settle: {result}")
            scene = invoke("inspect", {"kind": "scene"}, view["name"] + "-scene")
            if view["world"].casefold() not in json.dumps(scene).casefold():
                raise RuntimeError(f"The teleport has not reached {view['world']}: {scene}")
            image = invoke("capture", capture_args(view["name"], folder, False), view["name"])
            retain(image, folder)
            invoke("inspect", {"kind": "scene"}, view["name"] + "-scene")
    finally:
        invoke("camera", {"action": "freecam", "on": False}, "restore-camera")


if __name__ == "__main__":
    main()
