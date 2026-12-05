"""Capture tree-audit camera rows in an already running flat lane.

The player attaches the tree's cell; an independent absolute free camera frames it.
Synthetic input is not used. This runner does not launch a game, install a plugin, or edit a profile.
Without --execute it prints the plan and does not contact DevBench.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
from devbench_rows import UNSTARTED_RETRIES, call, capture_args, require_slot, retain  # noqa: E402
from lane import devbench_port, require_claim  # noqa: E402

FLAT_LANE = ROOT / "lanes/flat"
FRAME_VERSION = 9


def review_camera_rows(report, limit=12, extra_angles=(), camera_overrides=None):
    from tree_clipping import screenshots
    from tree_review import page_model
    selected = {row["id"] for section in page_model(report, [], limit)["sections"] for row in section["rows"]}
    findings = {row["id"]: row for row in report["findings"] if row["id"] in selected}
    rows = []
    for case in sorted(selected):
        finding = findings[case]
        base = screenshots([finding])["rows"][0]
        target = base["target"]
        distance = max(420., min(abs(finding.get("delta_units", 0.)), 900.))
        angles = [("Context", [distance, -distance, distance * .4]),
                  ("Second angle", [-distance * .8, -distance * .8, distance * .25])]
        if case in extra_angles:
            angles.append(("Overview", [distance, distance, max(900., distance)]))
        for angle, offset in angles:
            suffix = {"Context": "a", "Second angle": "b", "Overview": "c"}[angle]
            identity = f"review-{case}-{suffix}"
            override = (camera_overrides or {}).get(identity, {})
            frame_target = override.get("target", target)
            position = override.get("position", [value + shift for value, shift in zip(frame_target, offset)])
            if len(position) != 3 or len(frame_target) != 3 or not all(math.isfinite(value) for value in [*position, *frame_target]):
                raise ValueError(f"Invalid camera override for {identity}")
            delta = [value - origin for value, origin in zip(frame_target, position)]
            rows.append({**base, "target": frame_target, "reference_position": finding["tree_position"], "id": identity,
                         "angle": angle, "camera": {"position": position,
                         "yaw_degrees": math.degrees(math.atan2(delta[0], delta[1])),
                         "pitch_degrees": -math.degrees(math.atan2(delta[2], math.hypot(*delta[:2])))}})
    return {"rows": rows}


def completed_frames(previous, planned, folder):
    current = {item["row"]["id"]: item["row"] for item in planned}
    return {row["id"] for row in previous.get("rows", [])
            if previous.get("version") == FRAME_VERSION and row["id"] in current
            and row.get("camera") == current[row["id"]]["camera"]
            and (folder / f"{row['id']}.png").is_file()}


def camera_cell(position):
    return [math.floor(position[0] / 4096), math.floor(position[1] / 4096)]


def commands(row):
    position = row["camera"]["position"]
    yaw = row["camera"]["yaw_degrees"]
    pitch = row["camera"]["pitch_degrees"]
    return [
        ("console", {"command": "fw 0000081A", "capture": True}),
        ("console", {"command": "set gamehour to 12", "capture": True}),
        ("wait", {"ms": 2000}),
        ("camera", {"action": "freecam", "on": True}),
        ("camera", {"action": "drive", "x": position[0], "y": position[1], "z": position[2],
                    "yaw": math.radians(yaw), "pitch": math.radians(pitch)}),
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
        row = {**row, "worldspace_name": edid}
        planned.append({"row": row, "edid": edid, "calls": commands(row)})
    return planned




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
    if actual.get("camZ") is None or abs(actual["camZ"] - planned[2]) > 8:
        return False
    return actual.get("freeCam") and not actual.get("blockedBy")


def world_edid(scene):
    world = scene.get("worldspace") or scene.get("world") or {}
    if isinstance(world, str):
        return world
    if isinstance(world, dict):
        return world.get("editorId") or world.get("edid")
    return None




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
def move_to_reference(invoke, row):
    cell = row["cell"]
    invoke("console", {"command": f"cow {row['worldspace_name']} {cell[0]} {cell[1]}", "capture": True}, row["id"] + "-load-tree-cell")
    invoke("wait", {"until": "playerLoaded", "timeoutMs": 25000}, row["id"] + "-cell-loaded")
    attached = invoke("inspect", {"kind": "scene"}, row["id"] + "-cell-position")
    if (world_edid(attached) or "").casefold() != row["worldspace_name"].casefold():
        raise RuntimeError(f"Cell move reached the wrong worldspace for {row['id']}: {attached}")
    if camera_cell(attached["position"]) != cell:
        raise RuntimeError(f"Cell move did not attach at {cell}: {attached}")
    local, plugin = row["tree"].split(":", 1)
    resolved = invoke("papyrus", {"action": "call", "script": "Game", "function": "GetModByName",
                                 "args": [plugin]}, row["id"] + "-resolve-plugin")
    index = resolved.get("returned")
    if not isinstance(index, int) or not 0 <= index < 254:
        raise RuntimeError(f"No full plugin index for {row['tree']}: {resolved}")
    form = (index << 24) | int(local, 16)
    invoke("console", {"command": f"player.moveto {form:08X}", "capture": True}, row["id"] + "-attach-reference-cell")
    invoke("wait", {"until": "playerLoaded", "timeoutMs": 25000}, row["id"] + "-reference-loaded")
    scene = invoke("inspect", {"kind": "scene"}, row["id"] + "-reference-position")
    if (world_edid(scene) or "").casefold() != row["worldspace_name"].casefold():
        raise RuntimeError(f"Reference move reached the wrong worldspace for {row['id']}: {scene}")
    position = scene.get("position") or []
    if len(position) != 3 or not all(math.isfinite(value) for value in position) or math.dist(position[:2], row["reference_position"][:2]) > 4096:
        raise RuntimeError(f"Reference move did not attach near {row['tree']}: {scene}")




def dismiss_boxes(invoke, label):
    for index in range(16):
        menu = invoke("menu", {"action": "describe"}, f"{label}-menu-{index}")
        if not menu.get("messageBoxOpen"):
            if any(block.get("name") == "CombatAlertOverlayMenu" for block in menu.get("blockedBy", [])):
                invoke("menu", {"action": "close", "name": "CombatAlertOverlayMenu"}, f"{label}-close-combat-overlay")
                invoke("wait", {"ms": 100}, f"{label}-overlay-dispatch")
            return
        choice = menu.get("cancelIndex")
        invoke("menu", {"action": "accept", "index": 0 if choice is None or choice < 0 else choice}, f"{label}-accept-{index}")
        invoke("wait", {"ms": 100}, f"{label}-menu-dispatch")
    raise RuntimeError(f"Message boxes did not clear for {label}")


def capture_batch(invoke, planned, folder, completed):
    enable_god_mode(invoke)
    invoke("game", {"action": "setTimeScale", "scale": 1, "holdMs": 3600000}, "timescale")
    dismiss_boxes(invoke, "start")
    invoke("console", {"command": "set gamehour to 12", "capture": True}, "noon")
    invoke("console", {"command": "tdetect", "capture": True}, "detection")
    invoke("console", {"command": "tcai", "capture": True}, "combat-ai")
    done = list(completed)
    for item in planned:
        row = item["row"]
        if row["id"] in completed:
            continue
        dismiss_boxes(invoke, row["id"])
        result = None
        invoke("camera", {"action": "freecam", "on": False}, row["id"] + "-release-camera")
        invoke("camera", {"action": "setPov", "pov": "first"}, row["id"] + "-first-person")
        move_to_reference(invoke, row)
        for index, (tool, params) in enumerate(item["calls"]):
            result = invoke(tool, params, f"{row['id']}-{index}")
        dismiss_boxes(invoke, row["id"] + "-after")
        scene = invoke("inspect", {"kind": "scene"}, row["id"] + "-worldspace")
        if (world_edid(scene) or "").casefold() != item["edid"].casefold():
            raise RuntimeError(f"Wrong worldspace for {row['id']}: wanted {item['edid']}, got {scene}")
        if not pose_landed(row, result):
            for tool, params in item["calls"]:
                if tool == "camera":
                    invoke(tool, params, f"{row['id']}-retry")
            result = invoke("camera", {"action": "get"}, f"{row['id']}-pose")
        if not pose_landed(row, result):
            raise RuntimeError(f"Console pose did not reach the planned camera for {row['id']}: {result}")
        invoke("console", {"command": "set timescale to 1", "capture": True}, f"{row['id']}-timescale")
        invoke("wait", {"ms": 500}, f"{row['id']}-settle")
        args = capture_args(row["id"], folder, False)
        args["allowNative"] = True
        args["allowTimeScale"] = True
        args["excludeUi"] = False
        image = invoke("capture", args, row["id"])
        saved = retain(image, folder)
        target = folder / f"{row['id']}.png"
        if saved.resolve() != target.resolve():
            saved.replace(target)
        with Image.open(target) as source:
            marked = source.convert("RGB")
            if marked.width < 1600:
                raise RuntimeError(f"Capture must be at least 1600 pixels wide, got {marked.size}")
            draw = ImageDraw.Draw(marked)
            x, y = marked.width // 2, marked.height // 2
            color = (190, 255, 135)
            draw.ellipse((x-12, y-12, x+12, y+12), outline=(10, 20, 10), width=5)
            draw.ellipse((x-12, y-12, x+12, y+12), outline=color, width=2)
            for dx, dy in ((-24, 0), (24, 0), (0, -24), (0, 24)):
                draw.line((x+dx, y+dy, x+dx*.65, y+dy*.65), fill=color, width=3)
        marked.save(target)
        done.append(row["id"])
        manifest = {"version": FRAME_VERSION, "complete": False, "rows": [{"id": entry["row"]["id"], "case": entry["row"]["case"],
                    "caption": f"{entry['row']['angle']}. Green cross marks the target near the reviewed object. {entry['edid']} cell {entry['row']['cell']}.",
                    "angle": entry["row"]["angle"], "target": entry["row"]["target"], "camera": entry["row"]["camera"],
                    "method": "without ENB; grass and HUD hidden; reference cell attached; player position and worldspace checked; absolute free camera"} for entry in planned if entry["row"]["id"] in done]}
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Captured {len(done)}/{len(planned)}: {row['id']}", flush=True)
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
    parser.add_argument("--review-limit", type=int, default=12, help="unique trees per review category")
    parser.add_argument("--extra-angle", action="append", default=[], metavar="CASE", help="add a high opposite-side view of a case whose paired views are obscured")
    parser.add_argument("--retake-case", action="append", default=[], metavar="CASE", help="recapture an already completed case")
    parser.add_argument("--exclude-case", action="append", default=[], metavar="CASE", help="leave a case available in 3D without claiming a completed game frame")
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to((ROOT / ".scratch").resolve()):
        parser.error("Frames must remain under .scratch")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.review_limit < 1:
        parser.error("--review-limit must be at least 1")
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    override_path = out / "frame-overrides.json"
    overrides = json.loads(override_path.read_text(encoding="utf-8")) if override_path.is_file() else {}
    planned = plan_rows(review_camera_rows(report, args.review_limit, args.extra_angle, overrides), report["findings"])
    planned = [item for item in planned if item["row"]["case"] not in args.exclude_case]
    batch = planned[:args.limit] if args.limit else planned
    if not args.execute:
        print(json.dumps({"execute": False, "rows": [{"id": item["row"]["id"], "calls": item["calls"]} for item in planned]}, indent=2))
        return
    folder = out / "frames-review"
    folder.mkdir(parents=True, exist_ok=True)
    require_slot(args.who, FLAT_LANE)
    if (FLAT_LANE / "Game/d3d11.dll").is_file():
        raise RuntimeError("Launch the flat lane with --no-enb before capturing review frames")
    port = devbench_port(FLAT_LANE)

    def invoke(tool, params, label):
        require_claim(FLAT_LANE, args.who)
        for attempt in range(UNSTARTED_RETRIES + 1):
            try:
                result = call(tool, params, folder, label, port=port, timeout=120)
                break
            except RuntimeError as error:
                if "abandoned before entry" not in str(error) or attempt == UNSTARTED_RETRIES:
                    raise
        if result.get("ok") is False or result.get("error") or result.get("completed") is False:
            raise RuntimeError(f"{label}: {result}")
        if tool == "console" and any(word in line.casefold() for line in result.get("lines", [])
                                     for word in ("not found", "error", "invalid")):
            raise RuntimeError(f"{label}: console rejected {params['command']}: {result['lines']}")
        return result

    previous = json.loads((folder / "manifest.json").read_text(encoding="utf-8")) if (folder / "manifest.json").is_file() else {"rows": []}
    completed = completed_frames(previous, planned, folder) - {item["row"]["id"] for item in planned if item["row"]["case"] in args.retake_case}
    start = invoke("inspect", {"kind": "scene"}, "start-scene")
    start_camera = invoke("camera", {"action": "get"}, "start-camera")
    invoke("console", {"command": "tg", "capture": True}, "hide-grass")
    invoke("console", {"command": "tm", "capture": True}, "hide-hud")
    try:
        done = capture_batch(invoke, batch, folder, completed)
    finally:
        try:
            invoke("console", {"command": "tm", "capture": True}, "restore-hud")
            invoke("camera", {"action": "freecam", "on": False}, "restore-freecam")
            pov = start_camera.get("pov")
            if pov in ("first", "third", "vanity"):
                invoke("camera", {"action": "setPov", "pov": pov}, "restore-pov")
            restore_start(invoke, start)
        except Exception as error:
            print(f"restore failed: {error}", file=sys.stderr)
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {"rows": []}
    saved = done
    manifest["complete"] = set(saved) == {item["row"]["id"] for item in planned}
    manifest["unavailable_cases"] = args.exclude_case
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if args.limit is None and not manifest["complete"]:
        raise RuntimeError(f"Captured {len(saved)} of {len(planned)} rows")
    print(json.dumps({"captured": len(saved), "requested": len(batch), "folder": str(folder)}, indent=2))



if __name__ == "__main__":
    main()
