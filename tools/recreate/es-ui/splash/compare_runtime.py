"""Measure an actual menu capture against its lossless bitmap and listing banner."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import analyze_wallpaper as analysis
import grade_wallpaper as grading


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--repeat", type=Path)
    parser.add_argument("--movie", type=Path, default=grading.MO2 / "mods/Elder Souls - UI/interface/startmenu.swf")
    parser.add_argument("--parameters", type=Path, default=grading.HERE / "grade_parameters.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(grading.ROOT / ".scratch"):
        raise ValueError("Runtime evidence must remain under .scratch")
    p = json.loads(args.parameters.read_text(encoding="utf-8"))
    banner_path = grading.ROOT / "list/elder-souls.png"
    if grading.sha256(banner_path) != p["reference_sha256"]:
        raise ValueError("Banner differs from the fitted hash")
    actual = analysis.read_image(args.capture)
    bitmap, _ = analysis.bitmap(args.movie.read_bytes())
    height, width = actual.shape[:2]
    scale = min(width / 1280, height / 720)
    left, top = round((width - 1280*scale) / 2), round((height - 720*scale) / 2)
    expected = np.zeros_like(actual)
    art = cv2.resize(bitmap, (round(1280*scale), round(720*scale)), interpolation=cv2.INTER_LINEAR)
    expected[top:top+art.shape[0], left:left+art.shape[1]] = art
    y, x = np.indices((height, width))
    mask = ((x > left+100*scale) & (x < left+1050*scale) & (y > top+100*scale) &
            (y < top+650*scale) & ~((x > left+620*scale) & (x < left+690*scale) &
            (y > top+340*scale) & (y < top+405*scale)))
    art_width, art_height = (round(1280*p["presentation"]["art_scale"]),
                             round(630*p["presentation"]["art_scale"]))
    sx, sy = art_width / 2048, art_height / 1008
    source_to_live = np.array([[sx*scale, 0, left+(1280-art_width)//2*scale],
                              [0, sy*scale, top+((720-art_height)//2-376*sy)*scale], [0, 0, 1.]])
    target = grading.warp(analysis.read_image(banner_path), source_to_live @ np.linalg.inv(p["homography"]),
                          (width, height))
    result = {"capture": str(args.capture), "capture_sha256": grading.sha256(args.capture),
              "movie_sha256": grading.sha256(args.movie), "size": [width, height],
              "splash_rectangle": [left, top, art.shape[1], art.shape[0]], "mask_pixels": int(mask.sum()),
              "compiled_bitmap_mae_255": (np.abs(actual[mask]-expected[mask]).mean(0)*255).tolist(),
              "banner_mae_255": (np.abs(actual[mask]-target[mask]).mean(0)*255).tolist(),
              "top20_max_255": int((actual[:20]*255).max()),
              "left_side_max_255": int((actual[:, :left]*255).max()) if left else None,
              "right_side_top_max_255": int((actual[:round(height*.6), left+art.shape[1]:]*255).max()) if left else None,
              "repeat_rgb_equal": bool(np.array_equal(actual, analysis.read_image(args.repeat))) if args.repeat else None,
              "method": "Actual native window grid; expected bitmap uses one bilinear viewport resize. Banner is warped once into this grid. Artwork mask excludes menu and cursor. Repeat compares RGB, not optional PNG alpha. Native engine screenshots can omit ENB overlays; inspect the real window before declaring it settled."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
