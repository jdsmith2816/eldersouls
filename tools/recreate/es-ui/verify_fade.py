"""Record real HUD alpha samples while an engine menu or dialogue changes modes."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

from verify_game import DevBench


def trace(db, tool, args, output, label, target, capture=False):
    output.mkdir(parents=True, exist_ok=True)
    operations = [{"op": "call", "path": "_root.HUDMovieBaseInstance.GetESUIMetrics", "args": [i]} for i in range(5)]
    operations.append({"op": "call", "path": "_root.HUDMovieBaseInstance.GetESUIGoldMetrics"})
    operations.append({"op": "call", "path": "_root.HUDMovieBaseInstance.GetESUISQMMetrics"})
    samples = []
    future = None
    with ThreadPoolExecutor(max_workers=1) as executor:
        started = time.monotonic()
        trigger = db.call(tool, args)
        while time.monotonic() - started < (3 if capture else 1.2):
            before = (time.monotonic() - started) * 1000
            result = db.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": operations})
            rows = [row["value"] for row in result["results"]]
            after = (time.monotonic() - started) * 1000
            samples.append({"beforeMs": before, "afterMs": after, "rows": rows})
            alpha = rows[0]["alpha"]
            if capture and future is None and 5 < alpha < 95:
                future = executor.submit(db.call, "capture", {"kind": "native", "excludeUi": False, "cleanup": True,
                    "outDir": str(output.resolve()), "checkpointId": label + "-mid"})
        captured = future.result() if future else None
    same = all(max(row["alpha"] for row in sample["rows"]) - min(row["alpha"] for row in sample["rows"]) < 0.001 for sample in samples)
    drawable = all(row["visible"] for sample in samples for row in sample["rows"] if row["alpha"] > 0)
    final = samples[-1]["rows"]
    reached = all(abs(row["alpha"] - target) < 0.001 and row["visible"] == (target > 0) for row in final)
    initial = 100 - target
    changes = [i for i, sample in enumerate(samples) if sample["rows"][0]["alpha"] != initial]
    ends = [i for i, sample in enumerate(samples) if sample["rows"][0]["alpha"] == target]
    duration = None
    if changes and ends:
        first, end = changes[0], ends[0]
        if first > 0 and end > first:
            duration = [samples[end - 1]["beforeMs"] - samples[first]["afterMs"],
                        samples[end]["afterMs"] - samples[first - 1]["beforeMs"]]
    result = {"trigger": trigger, "samples": samples, "sharedAlpha": same,
        "drawableUntilZero": drawable, "reachedTarget": reached, "target": target,
        "durationRangeMs": duration, "capturePerturbsTiming": capture, "capture": captured}
    (output / (label + ".json")).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key not in {"samples", "trigger"}}, indent=2))
    if not same or not drawable or not reached:
        raise AssertionError("The group did not share its alpha, drawable state, or target")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    db = DevBench()
    trace(db, "menu", {"action": "open", "name": "TweenMenu"}, args.output, "menu-out", 0, args.capture)
    trace(db, "menu", {"action": "close", "name": "TweenMenu"}, args.output, "menu-in", 100, args.capture)


if __name__ == "__main__":
    main()
