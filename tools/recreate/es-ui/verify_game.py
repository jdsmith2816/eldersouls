"""Measure the real HUD clips and capture the current Dev - Classic game frame."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
import urllib.request

from PIL import Image
BREATH = json.loads((Path(__file__).parent / "layout.json").read_text(encoding="utf-8"))["breath"]
CANONICAL = [("Signet", 66, 39, 79.2, 79.2), ("Health", 137.2, 59.75, 664, 14.8),
             ("Magicka", 137.2, 72.3, 664, 14.25), ("Stamina", 137.2, 83.3, 664, 15.15),
             ("Compass", 141.265, 31.97, 254.555, 25.2),
             ("Breath", BREATH["x"], BREATH["y"], BREATH["width"], BREATH["height"])]
BARS = {"Health": 1, "Magicka": 2, "Stamina": 3, "Breath": 5}


class DevBench:
    def __init__(self, port=8921):
        self.port = port

    def call(self, tool, args):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/tool/{tool}",
            data=json.dumps(args).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read())
        if result.get("ok") is False or "error" in result:
            raise ValueError(result)
        return result

    def metrics(self):
        result = self.call("gfx", {"op": "call", "menu": "HUD Menu",
            "path": "_root.HUDMovieBaseInstance.GetESUIMetrics"})["value"]
        rows = self.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
            {"op": "call", "path": "_root.HUDMovieBaseInstance.GetESUIMetrics", "args": [i]}
            for i in range(len(CANONICAL))]})["results"]
        result["rows"] = [row["value"] for row in rows]
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolution", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--maximum", type=float)
    parser.add_argument("--label", default="hud")
    parser.add_argument("--prompt", action="store_true")
    args = parser.parse_args()
    width, height = map(int, args.resolution.split("x"))
    db = DevBench()
    if args.prompt:
        db.call("camera", {"action": "setPov", "pov": "first"})
        for command in ("player.setpos x -630", "player.setpos y 2100", "player.setangle z 0", "player.setangle x 40"):
            db.call("console", {"command": command})
        time.sleep(0.2)
        db.call("console", {"command": "player.setangle x 25"})
        deadline = time.monotonic() + 4
        while True:
            alpha = db.call("gfx", {"op": "get", "menu": "HUD Menu",
                "path": "_root.HUDMovieBaseInstance.RolloverNameInstance._alpha"})["value"]
            if alpha > 0:
                break
            if time.monotonic() > deadline:
                raise ValueError("The real container target did not show its name")
            time.sleep(0.02)
    if args.maximum is not None:
        for stat in ("health", "magicka", "stamina"):
            db.call("console", {"command": f"player.setav {stat} {args.maximum}"})
        deadline = time.monotonic() + 15
        while True:
            metrics = db.metrics()
            if all(abs(value - args.maximum) < 0.01 for value in metrics["maxima"]):
                break
            if time.monotonic() > deadline:
                raise ValueError(f"The Papyrus maximum feed did not converge: {metrics['maxima']}")
            time.sleep(0.1)
    else:
        metrics = db.metrics()
    args.output.mkdir(parents=True, exist_ok=True)
    capture = db.call("capture", {"kind": "native", "excludeUi": False, "cleanup": True,
        "outDir": str(args.output.resolve()), "checkpointId": args.label, "resolveRealPath": True})
    image = Path(capture.get("realPath", capture["path"]))
    with Image.open(image) as frame:
        if frame.size != (width, height):
            raise ValueError(f"Wrong render size: {frame.size}, expected {(width, height)}")
        if max(high for low, high in frame.convert("RGB").getextrema()) < 20:
            raise ValueError("The capture is black; the rendered frame is not ready")
    content_width = min(width, height * 16 / 9)
    content_height = min(height, width * 9 / 16)
    left, top = (width - content_width) / 2, (height - content_height) / 2
    stage = metrics["visibleRect"]
    sx, sy = width / stage["width"], height / stage["height"]
    rows = []
    if len(metrics["rows"]) != len(CANONICAL):
        raise ValueError(f"The HUD did not return all {len(CANONICAL)} element bounds")
    for index, row in enumerate(metrics["rows"]):
        actual_x = (row["xMin"] - stage["x"]) * sx
        actual_y = (row["yMin"] - stage["y"]) * sy
        name, canonical_x, canonical_y, canonical_width, canonical_height = CANONICAL[index]
        if row["name"] != name:
            raise ValueError(f"Wrong element order: {row['name']}, expected {name}")
        if 1 <= index <= 3:
            canonical_width = 24 + 640 * min(1, max(0, metrics["maxima"][index - 1] / 950))
        expected_x = left + canonical_x * content_width / 1280
        expected_y = top + canonical_y * content_height / 720
        actual_width = (row["xMax"] - row["xMin"]) * sx
        expected_width = canonical_width * content_width / 1280
        actual_height = (row["yMax"] - row["yMin"]) * sy
        expected_height = canonical_height * content_height / 720
        result = {"element": row["name"], "actual": [actual_x, actual_y, actual_width, actual_height],
            "expected": [expected_x, expected_y, expected_width, expected_height],
            "offsetPx": [actual_x - expected_x, actual_y - expected_y, actual_width - expected_width, actual_height - expected_height],
            "alpha": row["alpha"], "visible": row["visible"]}
        rows.append(result)
    bar_results = db.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
        {"op": "call", "path": "_root.HUDMovieBaseInstance.GetESUIBarMetrics", "args": [i, j]}
        for i in range(len(BARS)) for j in range(4)]})["results"]
    bar_measurements, bar_errors = [], []
    for index, (name, row_index) in enumerate(BARS.items()):
        bar = {"name": name, "pieces": [raw["value"] for raw in bar_results[index * 4:index * 4 + 4]]}
        pieces = {piece["name"]: {**piece,
            "xMin": (piece["xMin"] - stage["x"]) * sx,
            "xMax": (piece["xMax"] - stage["x"]) * sx,
            "yMin": (piece["yMin"] - stage["y"]) * sy,
            "yMax": (piece["yMax"] - stage["y"]) * sy} for piece in bar["pieces"]}
        left_cap, center, right_cap, fill = [pieces[name] for name in ("Left", "Center", "Right", "Fill")]
        deltas = {"leftCapToOrigin": left_cap["xMin"] - rows[row_index]["actual"][0],
            "leftCapToFill": left_cap["xMax"] - fill["xMin"],
            "rightCapToFill": right_cap["xMin"] - fill["xMax"],
            "backgroundLeft": center["xMin"] - fill["xMin"],
            "backgroundRight": center["xMax"] - fill["xMax"]}
        if any(abs(value) > 1 for value in deltas.values()):
            bar_errors.append({"bar": bar["name"], "offsetPx": deltas})
        bar_measurements.append({"bar": bar["name"], "piecesPx": pieces, "offsetPx": deltas})
    right_ends = [bar["piecesPx"]["Right"]["xMax"] for bar in bar_measurements[:3]]
    if max(metrics["maxima"]) - min(metrics["maxima"]) < 0.01 and max(right_ends) - min(right_ends) > 1:
        bar_errors.append({"unequalRightEndsPx": right_ends})
    preset = json.loads((Path(__file__).parent / "dist/build-audit.json").read_text())["nativePreset"]["rows"]
    native_results = db.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
        {"op": "call", "path": "_root.HUDMovieBaseInstance.GetESUINativeMetrics", "args": [i]}
        for i in range(len(preset))]})["results"]
    native_measurements = []
    native_errors = []
    for expected, raw in zip(preset, native_results):
        row = raw["value"]
        if row["path"].rsplit(".", 1)[-1] in {"Health", "Magica", "Stamina", "CompassShoutMeterHolder"}:
            continue
        if expected.get("owner"):
            native_measurements.append(row)
            continue
        if not row["available"]:
            if ".QuestUpdateBaseInstance." not in row["path"]:
                native_errors.append(f"Native HUD clip is missing: {row['path']}")
            native_measurements.append(row)
            continue
        if not all(isinstance(row.get(field), (int, float)) for field in ("x", "y", "scaleX", "scaleY")):
            native_errors.append(f"Native HUD clip has no live transform: {row['path']}")
            native_measurements.append(row)
            continue
        actual = [(row["x"] - stage["x"]) * sx, (row["y"] - stage["y"]) * sy]
        target = [left + expected["x"] * content_width / 1280, top + expected["y"] * content_height / 720]
        offsets = [a - b for a, b in zip(actual, target)]
        if any(abs(value) > 2 for value in offsets):
            native_errors.append(f"Native HUD clip moved: {row['path']}: {offsets}")
        if abs(row["scaleX"] - expected["scaleX"] * metrics["content"]["scale"]) > 0.01 or abs(row["scaleY"] - expected["scaleY"] * metrics["content"]["scale"]) > 0.01:
            native_errors.append(f"Native HUD clip scale changed: {row}")
        native_measurements.append({"path": row["path"], "actual": actual, "expected": target,
                                    "offsetPx": offsets, "scaleX": row["scaleX"], "scaleY": row["scaleY"], "alpha": row["alpha"]})
    configuration = db.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
        {"op": "get", "path": "_root.HUDDummy._visible"},
        {"op": "get", "path": "_root.HUDDummy.Crosshair._xscale"},
        {"op": "get", "path": "_root.HUDDummy.Crosshair._alpha"},
        {"op": "get", "path": "_root.HUDMovieBaseInstance.Crosshair._alpha"}]})["results"]
    configuration_values = [row["value"] for row in configuration]
    if configuration_values != [False, 21, 100, 100]:
        native_errors.append(f"HUD helper or crosshair configuration changed: {configuration_values}")
    result = {"resolution": [width, height], "contentRectPx": [left, top, content_width, content_height],
        "metrics": metrics, "measurements": rows, "capture": capture,
        "corePassed": all(abs(delta) <= 2 for row in rows for delta in row["offsetPx"])}
    result["nativeMeasurements"] = native_measurements
    result["configuration"] = {"HUDDummyVisible": configuration_values[0],
        "dummyCrosshairScale": configuration_values[1], "dummyCrosshairAlpha": configuration_values[2],
        "crosshairAlpha": configuration_values[3]}
    result["nativeErrors"] = native_errors
    result["nativePassed"] = not native_errors
    result["barMeasurements"] = bar_measurements
    result["barErrors"] = bar_errors
    result["barPassed"] = not bar_errors
    if args.prompt:
        fields = ("_width", "_height", "text", "_alpha", "_visible")
        prompt_raw = db.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
            {"op": "get", "path": "_root.HUDMovieBaseInstance." + name + "." + field}
            for name in ("RolloverNameInstance", "RolloverInfoInstance") for field in fields]})["results"]
        prompt = []
        for index, name in enumerate(("RolloverNameInstance", "RolloverInfoInstance")):
            values = {field: prompt_raw[index * len(fields) + j]["value"] for j, field in enumerate(fields)}
            native = next(row for row in native_measurements if row["path"].endswith("." + name))
            x, y = native["actual"]
            bounds = [x, y, x + values["_width"] * sx, y + values["_height"] * sy]
            inside = bounds[0] >= left and bounds[1] >= top and bounds[2] <= left + content_width and bounds[3] <= top + content_height
            prompt.append({"clip": name, "text": values["text"], "alpha": values["_alpha"],
                "visible": values["_visible"], "boundsPx": bounds, "insideContent": inside})
        result["prompt"] = prompt
        result["promptPassed"] = all(row["insideContent"] for row in prompt) and prompt[0]["alpha"] > 0 and bool(prompt[0]["text"].strip())
        result["promptNote"] = "The base preset disables the key icon; containers do not supply item-value information."
        with Image.open(image) as frame:
            crop_top = max(0, int(min(row["boundsPx"][1] for row in prompt)) - 8)
            crop_bottom = min(height, int(max(row["boundsPx"][3] for row in prompt)) + 8)
            frame.crop((int(left), crop_top, int(left + content_width), crop_bottom)).save(args.output / (args.label + "-prompt.png"))
    result["passed"] = result["corePassed"] and result["nativePassed"] and result["barPassed"] and result.get("promptPassed", True)
    (args.output / (args.label + ".json")).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"passed": result["passed"], "rows": rows}, indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
