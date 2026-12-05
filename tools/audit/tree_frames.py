"""Capture tree-audit camera rows in an already running flat lane.

Console commands position the player. First person makes that pose the camera.
Synthetic input is not used. This runner does not launch a game, install a plugin, or edit a profile.
Without --execute it prints the plan and does not contact DevBench.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
from devbench_rows import call, capture_args, require_slot, retain  # noqa: E402
from lane import devbench_port  # noqa: E402

FLAT_LANE = ROOT / "lanes/flat"
EYE_HEIGHT = 128.0


def camera_cell(position):
    return [math.floor(position[0] / 4096), math.floor(position[1] / 4096)]


def commands(row, edid):
    position = row["camera"]["position"]
    cell = camera_cell(position)
    yaw = row["camera"]["yaw_degrees"]
    pitch = row["camera"]["pitch_degrees"]
    return [
        ("camera", {"action": "freecam", "on": False}),
        ("camera", {"action": "setPov", "pov": "first"}),
        ("console", {"command": f"cow {edid} {cell[0]} {cell[1]}", "capture": True}),
        ("wait", {"until": "playerLoaded", "timeoutMs": 25000}),
        ("console", {"command": "fw 0000081A", "capture": True}),
        ("wait", {"ms": 2000}),
        ("wait", {"until": "noBlockingMenu", "timeoutMs": 25000}),
        ("console", {"command": f"player.setpos x {position[0]}", "capture": True}),
        ("console", {"command": f"player.setpos y {position[1]}", "capture": True}),
        ("console", {"command": f"player.setpos z {position[2] - EYE_HEIGHT}", "capture": True}),
        ("console", {"command": f"player.setangle z {-yaw}", "capture": True}),
        ("console", {"command": f"player.setangle x {-pitch}", "capture": True}),
        ("camera", {"action": "get"}),
    ]


def plan_rows(screenshots, findings):
    by_case = {row["id"]: row for row in findings}
    planned = []
    for row in screenshots["rows"]:
        finding = by_case.get(row["case"])
        edid = finding.get("worldspace_name") if finding else None
        if not edid or any(char.isspace() for char in edid):
            raise ValueError(f"{row['id']} has no console world editor id")
        planned.append({"row": row, "edid": edid, "calls": commands(row, edid)})
    return planned


def position_correction(commanded_feet, actual_camera, planned_camera):
    if any(value is None for value in actual_camera):
        return None
    delta = [planned - actual for planned, actual in zip(planned_camera, actual_camera)]
    if all(abs(error) <= 8 for error in delta):
        return None
    return [feet + error for feet, error in zip(commanded_feet, delta)]


def angle_error(actual_rad, planned_rad):
    if actual_rad is None or not math.isfinite(actual_rad):
        return None
    return math.remainder(planned_rad - actual_rad, 2 * math.pi)


def pose_landed(row, actual):
    planned = row["camera"]["position"]
    point = [actual.get("camX"), actual.get("camY")]
    if any(value is None or abs(value - wanted) > 96 for value, wanted in zip(point, planned[:2])):
        return False
    for key, degrees in (("camYaw", row["camera"]["yaw_degrees"]), ("camPitch", row["camera"]["pitch_degrees"])):
        error = angle_error(actual.get(key), math.radians(degrees))
        if error is None or abs(error) > 0.3:
            return False
    return actual.get("pov") == "first" and not actual.get("freeCam") and not actual.get("blockedBy")


def world_edid(scene):
    world = scene.get("worldspace") or scene.get("world") or {}
    if isinstance(world, str):
        return world
    if isinstance(world, dict):
        return world.get("editorId") or world.get("edid")
    return None


def correct_pose(invoke, row, actual, label):
    planned = row["camera"]["position"]
    feet = [planned[0], planned[1], planned[2] - EYE_HEIGHT]
    corrected = position_correction(feet, [actual.get(key) for key in ("camX", "camY", "camZ")], planned)
    if corrected:
        for axis, value in zip("xyz", corrected):
            invoke("console", {"command": f"player.setpos {axis} {value}", "capture": True}, f"{label}-correct-{axis}")
    for axis, commanded, key in (("z", row["camera"]["yaw_degrees"], "camYaw"), ("x", row["camera"]["pitch_degrees"], "camPitch")):
        planned_rad = math.radians(commanded)
        error = angle_error(actual.get(key), planned_rad)
        if error is None or abs(error) <= 0.05:
            continue
        adjusted = commanded + math.degrees(error)
        invoke("console", {"command": f"player.setangle {axis} {adjusted}", "capture": True}, f"{label}-angle-{axis}")
        follow = invoke("camera", {"action": "get"}, f"{label}-angle-read-{axis}")
        follow_error = angle_error(follow.get(key), planned_rad)
        if follow_error is not None and abs(follow_error) > abs(error):
            invoke("console", {"command": f"player.setangle {axis} {commanded - math.degrees(error)}", "capture": True}, f"{label}-angle-flip-{axis}")
    invoke("camera", {"action": "setPov", "pov": "first"}, f"{label}-pov")
    return invoke("camera", {"action": "get"}, f"{label}-pose")


def enable_god_mode(invoke):
    import re
    for _ in range(2):
        lines = invoke("console", {"command": "tgm", "capture": True}, "god-mode").get("lines") or []
        text = " ".join(lines).casefold()
        if re.search(r"god mode\W+(on|enabled)", text):
            return
        if not re.search(r"god mode\W+(off|disabled)", text):
            return
    raise RuntimeError("God mode did not report enabled")


def dismiss_boxes(invoke, label):
    for index in range(4):
        menu = invoke("menu", {"action": "describe"}, f"{label}-menu-{index}")
        if not menu.get("messageBoxOpen"):
            return
        choice = menu.get("cancelIndex")
        invoke("menu", {"action": "accept", "index": 0 if choice is None or choice < 0 else choice}, f"{label}-accept-{index}")


def capture_batch(invoke, planned, folder, completed):
    enable_god_mode(invoke)
    invoke("game", {"action": "setTimeScale", "scale": 1, "holdMs": 3600000}, "timescale")
    dismiss_boxes(invoke, "start")
    done = list(completed)
    for item in planned:
        row = item["row"]
        if row["id"] in completed:
            continue
        dismiss_boxes(invoke, row["id"])
        result = None
        for index, (tool, params) in enumerate(item["calls"]):
            result = invoke(tool, params, f"{row['id']}-{index}")
        dismiss_boxes(invoke, row["id"] + "-after")
        if not pose_landed(row, result):
            for tool, params in item["calls"]:
                if tool == "console" and params["command"].startswith(("player.setpos", "player.setangle")):
                    invoke(tool, params, f"{row['id']}-retry")
            invoke("camera", {"action": "setPov", "pov": "first"}, f"{row['id']}-pov")
            result = invoke("camera", {"action": "get"}, f"{row['id']}-pose")
        if not pose_landed(row, result):
            raise RuntimeError(f"Console pose did not reach the planned camera for {row['id']}: {result}")
        invoke("console", {"command": "set timescale to 1", "capture": True}, f"{row['id']}-timescale")
        invoke("wait", {"ms": 500}, f"{row['id']}-settle")
        args = capture_args(row["id"], folder, False)
        args["allowNative"] = True
        args["allowTimeScale"] = True
        args["excludeUi"] = True
        try:
            image = invoke("capture", args, row["id"])
        except RuntimeError:
            native = capture_args(row["id"], folder, True)
            native["allowTimeScale"] = True
            image = invoke("capture", native, row["id"] + "-native")
        saved = retain(image, folder)
        target = folder / f"{row['id']}.png"
        if saved.resolve() != target.resolve():
            saved.replace(target)
        done.append(row["id"])
        manifest = {"complete": False, "rows": [{"id": item["row"]["id"], "case": item["row"]["case"],
                    "caption": f"{item['row']['id']} {item['row'].get('judge', '')} {item['edid']} {item['row']['cell']}".strip(),
                    "method": "console"} for item in planned if item["row"]["id"] in done]}
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    planned_ids = [item["row"]["id"] for item in planned]
    return [row_id for row_id in planned_ids if row_id in set(done)]


def restore_start(invoke, scene):
    edid = world_edid(scene)
    position = scene.get("position")
    if not edid or not position or len(position) < 3:
        return False
    cell = camera_cell(position)
    invoke("console", {"command": f"cow {edid} {cell[0]} {cell[1]}", "capture": True}, "restore-cow")
    invoke("wait", {"until": "playerLoaded", "timeoutMs": 25000}, "restore-loaded")
    for axis, value in zip("xyz", position[:3]):
        invoke("console", {"command": f"player.setpos {axis} {value}", "capture": True}, f"restore-{axis}")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/clipping")
    parser.add_argument("--who", default="TreeAudit")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--limit", type=int, help="capture only the first N planned rows")
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to((ROOT / ".scratch").resolve()):
        parser.error("Frames must remain under .scratch")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    screenshots = json.loads((out / "screenshot-rows.json").read_text(encoding="utf-8"))
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    planned = plan_rows(screenshots, report["findings"])
    batch = planned[:args.limit] if args.limit else planned
    if not args.execute:
        print(json.dumps({"execute": False, "rows": [{"id": item["row"]["id"], "calls": item["calls"]} for item in planned]}, indent=2))
        return
    folder = out / "frames"
    folder.mkdir(parents=True, exist_ok=True)
    require_slot(args.who, FLAT_LANE)
    port = devbench_port(FLAT_LANE)

    def invoke(tool, params, label):
        result = call(tool, params, folder, label, port=port, timeout=120)
        if result.get("ok") is False or result.get("error") or result.get("completed") is False:
            raise RuntimeError(f"{label}: {result}")
        return result

    previous = json.loads((folder / "manifest.json").read_text(encoding="utf-8")) if (folder / "manifest.json").is_file() else {"rows": []}
    completed = {row["id"] for row in previous.get("rows", []) if (folder / f"{row['id']}.png").is_file()}
    start = invoke("inspect", {"kind": "scene"}, "start-scene")
    start_camera = invoke("camera", {"action": "get"}, "start-camera")
    try:
        done = capture_batch(invoke, batch, folder, completed)
    finally:
        try:
            invoke("camera", {"action": "freecam", "on": False}, "restore-freecam")
            pov = start_camera.get("pov")
            if pov in ("first", "third", "vanity"):
                invoke("camera", {"action": "setPov", "pov": pov}, "restore-pov")
            restore_start(invoke, start)
        except Exception as error:
            print(f"restore failed: {error}", file=sys.stderr)
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {"rows": []}
    saved = [item["row"]["id"] for item in planned if (folder / f"{item['row']['id']}.png").is_file()]
    manifest["complete"] = len(saved) == len(planned)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if args.limit is None and not manifest["complete"]:
        raise RuntimeError(f"Captured {len(saved)} of {len(planned)} rows")
    print(json.dumps({"captured": len(saved), "requested": len(batch), "folder": str(folder)}, indent=2))



if __name__ == "__main__":
    main()
