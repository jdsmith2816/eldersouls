"""Measure every loaded SkyUI widget and moreHUD panel against the 16:9 layout."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from verify_game import DevBench

HERE = Path(__file__).resolve().parent
LAYOUT = json.loads((HERE / "layout.json").read_text(encoding="utf-8"))
WIDGETS = {
    "soulsquickmenu/sqmwidget.swf": (125, 425, 80),
    "skyui/activeeffects.swf": (LAYOUT["activeEffects"]["x"], LAYOUT["activeEffects"]["y"], 100),
}
SQM_CHILDREN = {
    "leftIcon": (75, 523), "rightIcon": (247, 523),
    "shoutIcon": (153, 469), "potionIcon": (167, 595),
    "potionCounter": (195, 634), "upName": (139, 405),
    "leftName": (-99, 469), "rightName": (225, 469), "downName": (139, 657),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolution", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--label", default="composition")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    core_label = args.label + "-native"
    core = subprocess.run([sys.executable, str(HERE / "verify_game.py"),
        "--resolution", args.resolution, "--output", str(args.output), "--label", core_label])
    native = json.loads((args.output / (core_label + ".json")).read_text())
    width, height = native["resolution"]
    stage = native["metrics"]["visibleRect"]
    left, top, content_width, content_height = native["contentRectPx"]
    scale = content_width / 1280
    sx, sy = width / stage["width"], height / stage["height"]
    db = DevBench()
    errors, widgets, panels, seen = [], [], [], set()
    gold = db.call("gfx", {"op": "call", "menu": "HUD Menu",
        "path": "_root.HUDMovieBaseInstance.GetESUIGoldMetrics"})["value"]

    def point(row: dict) -> list[float]:
        return [(row["x"] - stage["x"]) * sx, (row["y"] - stage["y"]) * sy]

    def compare(name: str, row: dict, canonical: tuple[float, float]) -> dict:
        actual = point(row)
        expected = [left + canonical[0] * scale, top + canonical[1] * scale]
        offset = [a - b for a, b in zip(actual, expected)]
        if any(abs(delta) > 2 for delta in offset):
            errors.append({"element": name, "offsetPx": offset})
        return {"element": name, "actual": actual, "expected": expected,
            "offsetPx": offset, "raw": row}

    gold_measurement = compare("Gold", gold, (1070, 640))
    gold_scale = 125 * native["metrics"]["content"]["scale"]
    if any(abs(gold[field] - gold_scale) > .01 for field in ("scaleX", "scaleY")):
        errors.append({"element": "Gold", "unexpectedScale": [gold["scaleX"], gold["scaleY"]]})

    for index in range(128):
        row = db.call("gfx", {"op": "call", "menu": "HUD Menu",
            "path": "_root.ESUIWidgetLoader.GetESUIWidgetMetrics", "args": [index]})["value"]
        if not isinstance(row, dict):
            raise ValueError("The patched SkyUI loader is not available")
        if "count" in row:
            break
        source = row.get("source", "").replace("\\", "/").lower()
        key = next((key for key in WIDGETS if source.endswith(key)), None)
        x, y = row["canonicalX"], row["canonicalY"]
        if key:
            seen.add(key)
            x, y, widget_scale = WIDGETS[key]
            if any(abs(row[field] - widget_scale) > .01 for field in ("scaleX", "scaleY")):
                errors.append({"element": key, "unexpectedScale": [row["scaleX"], row["scaleY"]]})
            if row["hAnchor"] != "left" or row["vAnchor"] != "top":
                errors.append({"element": key, "unexpectedAnchors": [row["hAnchor"], row["vAnchor"]]})
        if row["hAnchor"] in ("right", "center"):
            x -= row["width"] / (2 if row["hAnchor"] == "center" else 1)
        if row["vAnchor"] in ("bottom", "center"):
            y -= row["height"] / (2 if row["vAnchor"] == "center" else 1)
        widgets.append(compare(key or source or row["path"], row, (x, y)))
        if key == "soulsquickmenu/sqmwidget.swf":
            children = []
            for child, canonical in SQM_CHILDREN.items():
                child_row = db.call("gfx", {"op": "call", "menu": "HUD Menu",
                    "path": "_root.ESUIWidgetLoader.GetESUIWidgetMetrics", "args": [index, child]})["value"]
                if not child_row.get("available"):
                    errors.append({"element": child, "missing": True})
                else:
                    children.append(compare(child, child_row, canonical))
            widgets[-1]["children"] = children
    else:
        raise ValueError("More than 128 SkyUI widgets; the measurement was not complete")
    for key in WIDGETS.keys() - seen:
        errors.append({"element": key, "missing": True})
    for index, name in enumerate(("bottom", "inventory", "side")):
        row = db.call("gfx", {"op": "call", "menu": "HUD Menu",
            "path": "_root.ESUIMoreHUD.GetESUIPanelMetrics", "args": [index]})["value"]
        if not isinstance(row, dict):
            raise ValueError("The patched moreHUD movie is not available")
        # Convert the measured dynamic dimensions to the canonical design units.
        # The percentage anchors come from the pinned base moreHUD preset.
        if name == "bottom":
            canonical = (616.42, 720 - row["height"] / native["metrics"]["content"]["scale"])
        elif name == "inventory":
            canonical = (17.98, 720 - row["height"] / native["metrics"]["content"]["scale"])
        else:
            canonical = ((1280 - row["sideWidth"]) * .82, (720 - row["sideHeight"]) * .66)
        panels.append(compare("moreHUD " + name, row, canonical))
        expected_scale = 100 * native["metrics"]["content"]["scale"]
        if any(abs(row[field] - expected_scale) > .01 for field in ("scaleX", "scaleY")):
            errors.append({"element": "moreHUD " + name, "unexpectedScale": [row["scaleX"], row["scaleY"]]})
    result = {"resolution": [width, height], "contentRectPx": native["contentRectPx"],
        "nativeReport": core_label + ".json", "fullScreenCapture": native["capture"],
        "widgets": widgets, "panels": panels, "errors": errors,
        "passed": core.returncode == 0 and native["passed"] and not errors}
    result["gold"] = gold_measurement
    (args.output / (args.label + ".json")).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"passed": result["passed"], "errors": errors}, indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
