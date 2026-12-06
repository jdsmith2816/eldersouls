"""Refit the banner's broad colour fields and audit texture, SWF and runtime pixels."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import struct
import zlib

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import grade_wallpaper as grading
import build as splash

SOURCE_REGIONS = {"sky": (900, 660, 1100, 760), "water": (1000, 980, 1150, 1080),
                  "knight": (540, 810, 740, 1010)}
GAME_REGIONS = {"sky": (555, 220, 755, 345), "water": (615, 417, 815, 517),
                "knight": (310, 280, 510, 480)}
SOURCE_TO_GAME = np.array([[.625, 0, 0], [0, .625, -190], [0, 0, 1.]])


def read_image(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.float32) / 255


def bitmap(movie: bytes) -> tuple[np.ndarray, list[dict]]:
    _, tags = splash.swf_tags(movie)
    records = []
    image = None
    for code, tag in tags:
        if code not in (6, 20, 21, 35, 36, 90):
            continue
        body = splash.tag_body(tag)
        character = struct.unpack_from("<H", body)[0]
        records.append({"tag": code, "character": character, "bytes": len(body)})
        if character == splash.BITMAP:
            if code != 36 or body[2] != 5:
                raise ValueError("Splash must use lossless ARGB, not JPEG")
            width, height = struct.unpack_from("<HH", body, 3)
            argb = np.frombuffer(zlib.decompress(body[7:]), np.uint8).reshape(height, width, 4)
            if not np.all(argb[..., 0] == 255):
                raise ValueError("Splash must be opaque")
            image = argb[..., [1, 2, 3]].astype(np.float32) / 255
    if image is None:
        raise ValueError("Missing splash bitmap")
    return image, records


def region_metrics(image: np.ndarray, box: tuple[int, int, int, int]) -> dict:
    x0, y0, x1, y1 = box
    rgb = image[y0:y1, x0:x1].astype(np.float32) * 255
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    chroma = rgb - rgb.mean(axis=2, keepdims=True)
    high = gray - cv2.GaussianBlur(gray, (0, 0), 1)
    chroma_high = chroma - cv2.GaussianBlur(chroma, (0, 0), 1)
    result = {"luma_hf_rms_255": float(np.sqrt(np.mean(high**2))),
              "chroma_hf_rms_255": float(np.sqrt(np.mean(chroma_high**2)))}
    dx, dy = np.abs(np.diff(gray, axis=1)), np.abs(np.diff(gray, axis=0))
    for block in (4, 8):
        ex = np.arange(x0 + 1, x1) % block == 0
        ey = np.arange(y0 + 1, y1) % block == 0
        boundary = np.concatenate((dx[:, ex].ravel(), dy[ey, :].ravel()))
        interior = np.concatenate((dx[:, ~ex].ravel(), dy[~ey, :].ravel()))
        result[f"block{block}_excess_255"] = float(boundary.mean() - interior.mean())
        result[f"block{block}_boundary_ratio"] = float(boundary.mean() / interior.mean())
        result[f"block{block}_phase_edge_means_255"] = [
            float(np.concatenate((dx[:, np.arange(x0+1, x1) % block == phase].ravel(),
                                  dy[np.arange(y0+1, y1) % block == phase, :].ravel())).mean())
            for phase in range(block)]
    return result


def fit(raw: np.ndarray, reference: np.ndarray, parameters: dict) -> dict:
    from scipy.optimize import lsq_linear

    height, width = reference.shape[:2]
    homography = np.asarray(parameters["homography"])
    aligned_raw = grading.warp(raw, homography, (width, height))
    y, x = np.indices((height, width))
    mask = ((x > 80) & (x < 1800) & (y > 60) & (y < 1010) &
            (aligned_raw.min(2) > .03) & (aligned_raw.max(2) < .96) &
            ~((x > 490) & (x < 550) & (y > 380) & (y < 440)) &
            ~((x > 1640) & (y > 700)))
    train = mask & ((x//48 + y//48) % 4 != 0) & (x % 5 == 0) & (y % 5 == 0)
    held = mask & ((x//48 + y//48) % 4 == 0)
    coordinates = cv2.perspectiveTransform(np.stack((x, y), -1).reshape(-1, 1, 2).astype(np.float32),
                                          np.linalg.inv(homography)).reshape(height, width, 2)
    degree = parameters["banner_field"]["degree"]
    bx = grading.bernstein(np.clip(coordinates[..., 0] / 2048, 0, 1), degree)
    by = grading.bernstein(np.clip((coordinates[..., 1] - 376) / 1008, 0, 1), degree)
    fields = (by[..., :, None] * bx[..., None, :]).reshape(height, width, -1)
    p = parameters["preprocess"]
    clean = cv2.bilateralFilter(raw, p["diameter"], p["sigma_colour_255"] / 255, p["sigma_space"])
    base = grading.warp(grading.base_grade(clean, parameters), homography, (width, height))
    gate = np.clip((base @ np.array([.2126, .7152, .0722], np.float32)) /
                   parameters["banner_field"]["black_gate"], 0, 1)
    gate = gate * gate * (3 - 2 * gate)
    count = (degree + 1)**2
    regularizer = np.eye(2 * count) * parameters["fit"]["ridge"]
    prior = np.concatenate((np.ones(count), np.zeros(count)))
    coefficients = []
    statuses = []
    for channel in range(3):
        a = np.concatenate((fields[train] * base[train, channel, None],
                            fields[train] * gate[train, None]), axis=1).astype(np.float64)
        b = reference[train, channel].astype(np.float64)
        result = lsq_linear(np.concatenate((a, regularizer)), np.concatenate((b, regularizer @ prior)),
                            bounds=(np.concatenate((np.full(count, .15), np.full(count, -.3))),
                                    np.concatenate((np.full(count, 1.5), np.full(count, .3)))),
                            tol=1e-7, max_iter=60)
        if not result.success:
            raise ValueError(f"Banner fit failed: {result.message}")
        coefficients.append(result.x)
        statuses.append({"iterations": result.nit, "cost": result.cost, "status": result.message})
    parameters = copy.deepcopy(parameters)
    parameters["banner_field"]["coefficients"] = np.stack(coefficients, -1).tolist()
    predicted = grading.warp(grading.grade(raw, parameters), homography, (width, height))
    parameters["fit"].update(training_pixels=int(train.sum()), heldout_pixels=int(held.sum()),
                             heldout_mae_255=(np.abs(predicted[held] - reference[held]).mean(0) * 255).tolist(),
                             channels=statuses)
    return parameters


def panels(path: Path, images: list[tuple[str, np.ndarray]], box=None) -> None:
    pictures = [Image.fromarray(grading.pixels(image)) for _, image in images]
    if box:
        pictures = [picture.crop(box) for picture in pictures]
    width, height = pictures[0].size
    canvas = Image.new("RGB", (width * len(images), height + 34))
    draw = ImageDraw.Draw(canvas)
    for index, ((label, _), picture) in enumerate(zip(images, pictures)):
        canvas.paste(picture, (index * width, 34))
        draw.text((index * width + 4, 8), label, fill="white")
    canvas.save(path)


def audit(raw: np.ndarray, reference: np.ndarray, current: np.ndarray,
          embedded: np.ndarray, parameters: dict, output: Path, proposal_capture: Path | None) -> dict:
    p = parameters["preprocess"]
    clean = cv2.bilateralFilter(raw, p["diameter"], p["sigma_colour_255"] / 255, p["sigma_space"])
    base = grading.base_grade(raw, parameters)
    denoised = grading.base_grade(clean, parameters)
    proposal = grading.grade(raw, parameters)
    s = parameters["spatial"]
    radial = grading.radial_field(raw.shape[:2])
    c = np.asarray(parameters["rgb_polynomial_coefficients"], np.float32)
    stages = {"raw": raw, "bilateral": clean}
    for prefix, source in (("", raw), ("bilateral_", clean)):
        basis = grading.features(source)
        stages[prefix + "polynomial_only"] = np.clip(basis @ c, 0, 1)
        for label, glow, vignette in (("softness", 0, 0), ("glow", s["glow"], 0),
                                      ("vignette", s["glow"], s["vignette"])):
            stages[prefix + label] = np.clip(grading.spatial_basis(basis, source,
                s["radius_source_pixels"], s["threshold"], s["blend"], glow, vignette, radial) @ c, 0, 1)
    stages["proposal"] = proposal
    for name, box in SOURCE_REGIONS.items():
        panels(output / f"source-{name}-100pct.png", [("Raw BC1", raw), ("Current grade", base),
               ("Deblock only", denoised), ("Proposal", proposal)], box)
    texture = (grading.MO2 / "mods" / grading.TEXTURE).read_bytes()
    new = np.asarray(splash.splash_image(texture, parameters).convert("RGB"), np.float32) / 255
    Image.fromarray(grading.pixels(new)).save(output / "proposal-offline-1280x720.png")
    target = grading.warp(reference, SOURCE_TO_GAME @ np.linalg.inv(parameters["homography"]), (1280, 720))
    proposed = read_image(proposal_capture) if proposal_capture else new
    images = [("Banner aligned", target), ("Current in game", current),
              ("Proposal in game" if proposal_capture else "Proposal offline", proposed)]
    panels(output / "side-by-side-1280.png", images)
    y, x = np.indices((720, 1280))
    mask = ((x > 100) & (x < 1110) & (y > 100) & (y < 650) & (embedded.min(2) > .025) &
            ~((x > 1040) & (y > 440)) & ~((x > 630) & (x < 675) & (y > 350) & (y < 390)) &
            ~((x > 325) & (x < 370) & (y > 265) & (y < 300)))
    for name, box in GAME_REGIONS.items():
        panels(output / f"crop-{name}-100pct.png", images, box)
        panels(output / f"bitmap-runtime-{name}-100pct.png",
               [("Embedded lossless", embedded), ("Actual runtime", current)], box)
    return {"source_regions": SOURCE_REGIONS, "game_regions": GAME_REGIONS,
            "proposal_vs_offline_mae_255": (np.abs(proposed[mask] - new[mask]).mean(0)*255).tolist(),
            "mask_pixels": int(mask.sum()),
            "source_stages": {name: {region: region_metrics(image, box) for region, box in SOURCE_REGIONS.items()}
                              for name, image in stages.items()},
            "runtime": {name: {"mae_255": (np.abs(image[mask] - target[mask]).mean(0)*255).tolist(),
                         "regions": {region: region_metrics(image, box) for region, box in GAME_REGIONS.items()}}
                        for name, image in images},
            "runtime_vs_bitmap_crop_max_255": {name: float(np.abs(current[b[1]:b[3], b[0]:b[2]] -
                embedded[b[1]:b[3], b[0]:b[2]]).max() * 255) for name, b in GAME_REGIONS.items()},
            "limitations": "One fixed banner and one captured current frame. Native source only for BC1 lattice; BC1 uses 4x4 blocks, 8x8 is secondary. HF energy includes real painted detail, not only noise. Banner is resampled once to current native game layout. Spatial holdout is not an independent image. Broad Bernstein fields change colour/contrast, not artwork geometry or detail. No temporal-noise claim."}


def previews(texture: bytes, parameters: dict, output: Path, stack: Path,
             proposal_capture: Path | None) -> None:
    font = ImageFont.truetype("arial.ttf", 20)
    variants = []
    for vignette_scale, art_scale in ((1., 1.), (.5, 1.), (1., 1.075), (.5, 1.075)):
        p = copy.deepcopy(parameters)
        p["spatial"]["vignette"] *= vignette_scale
        p["presentation"]["art_scale"] = art_scale
        p["presentation"]["side_fade_width"] = 0 if art_scale > 1 else parameters["presentation"]["side_fade_width"]
        picture = splash.splash_image(texture, p).convert("RGB")
        label = f"Vignette {p['spatial']['vignette']:.3f}; framing {art_scale:.3f}; fade {p['presentation']['side_fade_width']}; offline"
        picture.save(output / f"variant-vignette{vignette_scale:g}-framing{art_scale:g}.png")
        variants.append((label, picture))
    sheet = Image.new("RGB", (2560, 1508))
    draw = ImageDraw.Draw(sheet)
    for index, (label, picture) in enumerate(variants):
        x, y = index % 2 * 1280, index // 2 * 754
        draw.text((x+8, y+7), label, fill="white", font=font)
        sheet.paste(picture, (x, y+34))
    sheet.save(output / "vignette-framing-variants.png")
    base = Image.open(stack).convert("RGB")
    fourth = Image.open(proposal_capture).convert("RGB") if proposal_capture else variants[0][1]
    fourth_label = (f"4. Banner fit, vignette {parameters['spatial']['vignette']:.3f}, " +
                    ("actual in-game capture" if proposal_capture else "OFFLINE render"))
    for count in (4, 5):
        result = Image.new("RGB", (1280, base.height + (count-3)*754))
        result.paste(base, (0, 0))
        draw = ImageDraw.Draw(result)
        for index, (label, picture) in enumerate([(fourth_label, fourth),
                (f"5. Lighter vignette {parameters['spatial']['vignette']/2:.3f}, 7.5 percent larger crop, no side fades, OFFLINE", variants[3][1])][:count-3]):
            top = base.height + index*754
            draw.rectangle((0, top, 1279, top+33), fill=(18, 18, 18))
            draw.text((8, top+7), label, fill="white", font=font)
            result.paste(picture, (0, top+34))
        result.save(output / f"menu-compare-stack-{count}.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parameters", type=Path, default=grading.HERE / "grade_parameters.json")
    parser.add_argument("--reference", type=Path, default=grading.ROOT / "list/elder-souls.png")
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--movie", type=Path, required=True)
    parser.add_argument("--fit", action="store_true")
    parser.add_argument("--output", type=Path, default=grading.ROOT / ".scratch/menu-grade2/audit")
    parser.add_argument("--stack", type=Path, help="Existing three-row curator comparison")
    parser.add_argument("--proposal-capture", type=Path, help="Native 1280x720 proposal capture for row four")
    args = parser.parse_args()
    args.parameters = args.parameters.resolve()
    args.reference = args.reference.resolve()
    args.current = args.current.resolve()
    args.movie = args.movie.resolve()
    if not args.output.resolve().is_relative_to(grading.ROOT / ".scratch"):
        raise ValueError("Generated artwork must remain under .scratch")
    args.output.mkdir(parents=True, exist_ok=True)
    parameters = json.loads(args.parameters.read_text(encoding="utf-8"))
    if grading.sha256(args.reference) != parameters["reference_sha256"]:
        raise ValueError("Banner differs from the fitted hash")
    raw = grading.decode_texture((grading.MO2 / "mods" / grading.TEXTURE).read_bytes())
    reference = read_image(args.reference)
    if args.fit:
        parameters = fit(raw, reference, parameters)
        (args.output / "fitted-parameters.json").write_text(json.dumps(parameters, indent=2)+"\n", encoding="utf-8")
    embedded, tags = bitmap(args.movie.read_bytes())
    Image.fromarray(grading.pixels(embedded)).save(args.output / "embedded-current.png")
    result = audit(raw, reference, read_image(args.current), embedded, parameters, args.output, args.proposal_capture)
    if args.stack:
        previews((grading.MO2 / "mods" / grading.TEXTURE).read_bytes(), parameters,
                 args.output, args.stack, args.proposal_capture)
    result.update(bitmap_tags=tags, input_sha256={str(p.relative_to(grading.ROOT)): grading.sha256(p)
                  for p in (args.parameters, args.reference, args.current, args.movie) +
                  ((args.proposal_capture.resolve(),) if args.proposal_capture else ())})
    (args.output / "metrics.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({name: item["mae_255"] for name, item in result["runtime"].items()}, indent=2))


if __name__ == "__main__":
    main()
