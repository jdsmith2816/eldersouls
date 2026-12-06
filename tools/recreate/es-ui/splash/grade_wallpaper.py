"""Fit and render the main-menu grade; generated artwork stays under .scratch."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "reconstruct"))
from paths import MO2, ROOT

TEXTURE = "Elder Souls - Main Menu Replacer/textures/interface/objects/Mainmenuwallpaper.dds"
TEXTURE_SHA256 = "1267dbbd5f0877346556c1079fee42674d649eb6de2c388001c083da32487fc1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode_texture(texture: bytes) -> np.ndarray:
    data = bytearray(texture)
    if hashlib.sha256(data).hexdigest() != TEXTURE_SHA256:
        raise ValueError("Wallpaper differs from the pinned original")
    if data[:4] != b"DDS " or struct.unpack_from("<I", data, 128)[0] != 72:
        raise ValueError("Expected BC1 sRGB DDS")
    struct.pack_into("<I", data, 128, 71)
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.float32) / 255


def features(rgb: np.ndarray) -> np.ndarray:
    r, g, b = np.moveaxis(rgb, -1, 0)
    return np.stack((r, g, b, r*r, g*g, b*b, r*g, r*b, g*b), axis=-1)


def spatial_basis(basis: np.ndarray, rgb: np.ndarray, radius: float,
                  threshold: float, blend: float, glow: float, vignette: float,
                  radial: np.ndarray) -> np.ndarray:
    luminance = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    weight = np.clip((luminance - threshold) / max(1 - threshold, .01), 0, 1)
    weight = weight * weight * (3 - 2 * weight)
    soft = cv2.GaussianBlur(basis, (0, 0), radius)
    halo = cv2.GaussianBlur(basis * weight[..., None], (0, 0), radius)
    result = basis + blend * weight[..., None] * (soft - basis) + glow * halo
    return result * (1 - vignette * radial[..., None])


def radial_field(shape: tuple[int, int]) -> np.ndarray:
    y, x = np.indices(shape, dtype=np.float32)
    # The artwork occupies rows 376:1384 of the padded 2048-square source.
    return np.clip(((x - 1024) / 1024)**2 + ((y - 880) / 504)**2, 0, 2) / 2


def grade(rgb: np.ndarray, parameters: dict) -> np.ndarray:
    p = parameters["spatial"]
    basis = spatial_basis(features(rgb), rgb, p["radius_source_pixels"],
                          p["threshold"], p["blend"], p["glow"], p["vignette"],
                          radial_field(rgb.shape[:2]))
    return np.clip(basis @ np.asarray(parameters["rgb_polynomial_coefficients"], dtype=np.float32), 0, 1)


def warp(image: np.ndarray, homography: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    return cv2.warpPerspective(image, homography, size, flags=cv2.INTER_LINEAR)


def pixels(image: np.ndarray) -> np.ndarray:
    return np.clip(image * 255, 0, 255).astype(np.uint8)


def laplacian(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image.astype(np.float32), cv2.COLOR_RGB2GRAY)
    return cv2.Laplacian(gray * 255, cv2.CV_32F)


def fit(raw: np.ndarray, reference: np.ndarray, seed: dict) -> dict:
    from scipy.optimize import minimize

    h, w = reference.shape[:2]
    H = np.asarray(seed["homography"])
    size = (w, h)
    aligned = warp(raw, H, size)
    target = reference
    radial = warp(radial_field(raw.shape[:2]), H, size)
    y, x = np.indices(target.shape[:2])
    mask = ((x > size[0]*.12) & (x < size[0]*.8) &
            (y > size[1]*.3) & (y < size[1]*.85) &
            (aligned.min(axis=2) > 15/255) & (aligned.max(axis=2) < 245/255))
    mask &= ~((x > 630) & (x < 670) & (y > 350) & (y < 390))
    # Hold out one of four 32-pixel tiles rather than interleaved pixels.
    train = mask & (((x // 32 + y // 32) % 4) != 0)
    edge_mask = cv2.erode(train.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    basis = warp(features(raw), H, size)
    target_edge = float(laplacian(target)[edge_mask].var())
    scale = float(np.sqrt(abs(np.linalg.det(H[:2, :2]))))
    history = []

    def solve(values: np.ndarray) -> tuple[float, np.ndarray]:
        radius, threshold, blend, glow, vignette = values
        transformed = spatial_basis(basis, aligned, radius * scale, threshold,
                                    blend, glow, vignette, radial)
        a = transformed[train].astype(np.float64)
        b = target[train].astype(np.float64)
        coefficients = np.linalg.lstsq(a, b, rcond=None)[0]
        predicted = np.clip(transformed @ coefficients, 0, 1).astype(np.float32)
        mse = float(np.square(predicted[train] - target[train]).mean())
        contrast = float(laplacian(predicted)[edge_mask].var())
        loss = mse + .0005 * np.log(max(contrast, 1e-8) / target_edge)**2
        history.append([*map(float, values), loss, mse, contrast])
        return loss, coefficients

    # Deterministic starts test whether bloom/vignette improve the colour-only fit.
    candidates = []
    for initial in ([2, .15, .5, .2, 0], [6, .3, .8, .6, .12]):
        result = minimize(lambda v: solve(v)[0], initial, method="Powell",
                          bounds=[(.5, 16), (0, .7), (0, 1), (0, 1.5), (0, .5)],
                          options={"maxiter": 5, "maxfev": 180, "xtol": .02, "ftol": 1e-5})
        loss, coefficients = solve(result.x)
        candidates.append((loss, result.x, coefficients, str(result.message)))
    loss, values, coefficients, status = min(candidates, key=lambda item: item[0])
    return {"texture_sha256": TEXTURE_SHA256, "homography": H.tolist(),
            "reference_size": [w, h], "rgb_polynomial_coefficients": coefficients.tolist(),
            "spatial": dict(zip(("radius_source_pixels", "threshold", "blend", "glow", "vignette"), map(float, values))),
            "fit": {"objective": loss, "status": status, "evaluations": len(history),
                    "starts": 2, "training_pixels": int(train.sum()),
                    "held_out_tiles": "(x//32+y//32)%4 == 0 at 1280x720",
                    "objective_definition": "RGB MSE in [0,1] plus 0.0005*log(Laplacian variance/reference variance)^2",
                    "candidate_objectives": [item[0] for item in candidates]},
            "versions": {"opencv": cv2.__version__, "numpy": np.__version__}}


def evidence(raw: np.ndarray, reference: np.ndarray, previous: np.ndarray,
             parameters: dict, output: Path) -> dict:
    h, w = reference.shape[:2]
    H = np.asarray(parameters["homography"])
    new = grade(raw, parameters)
    Image.fromarray(pixels(new)).save(output / "graded-wallpaper.png")
    aligned_raw = warp(raw, H, (w, h))
    images = [reference, warp(previous, H, (w, h)), warp(new, H, (w, h))]
    y, x = np.indices((h, w))
    mask = ((x > w*.12) & (x < w*.8) & (y > h*.3) & (y < h*.85) &
            (aligned_raw.min(axis=2) > 15/255) & (aligned_raw.max(axis=2) < 245/255))
    mask &= ~((x > 630) & (x < 670) & (y > 350) & (y < 390))
    edge_mask = cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    holdout = mask & (((x // 32 + y // 32) % 4) == 0)
    labels = ["1.5.3 settled reference", "Previous colour-only proposal", "New colour, bloom and vignette fit"]
    audit = {"resolution": [w, h], "metric_pixels": int(mask.sum()),
             "edge_pixels": int(edge_mask.sum()),
             "normalization": "All images warped to the identical 1280x720 reference grid before grayscale 4-neighbour Laplacian; no scalar resolution correction. Same eroded artwork mask excludes UI, logo, borders and cursor. Float RGB in [0,1], Laplacian in 8-bit units.",
             "limitations": "One captured reference, deterministic fit, two starts. Held-out spatial tiles are not an independent capture. Residual includes alignment, BC1, sampling and temporal ENB differences. Radius uses the homography's local affine scale during fitting; final metrics render the full source then warp.", "images": {}}
    for label, image in zip(labels, images):
        image = pixels(image).astype(np.float32) / 255
        audit["images"][label] = {"mae_255": (np.abs(image[mask]-reference[mask]).mean(axis=0)*255).tolist(),
                                  "heldout_mae_255": (np.abs(image[holdout]-reference[holdout]).mean(axis=0)*255).tolist(),
                                  "laplacian_variance": float(laplacian(image)[edge_mask].var())}
    canvas = Image.new("RGB", (w*3, h+28))
    draw = ImageDraw.Draw(canvas)
    for index, (label, image) in enumerate(zip(labels, images)):
        canvas.paste(Image.fromarray(pixels(image)), (index*w, 28))
        draw.text((index*w+8, 8), label, fill="white")
    canvas.save(output / "side-by-side.png")
    crops = {"knight-rim": (305, 280, 505, 480), "torches": (880, 195, 1080, 395),
             "fog": (530, 210, 730, 410)}
    for name, box in crops.items():
        crop = Image.new("RGB", (600, 228))
        draw = ImageDraw.Draw(crop)
        for index, (label, image) in enumerate(zip(labels, images)):
            crop.paste(Image.fromarray(pixels(image)).crop(box), (index*200, 28))
            draw.text((index*200+4, 8), label.split(" ")[0], fill="white")
        crop.save(output / f"crop-{name}-100pct.png")
    (output / "metrics.json").write_text(json.dumps(audit, indent=2)+"\n", encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--texture", type=Path, default=MO2 / "mods" / TEXTURE)
    parser.add_argument("--parameters", type=Path, default=HERE / "grade_parameters.json")
    parser.add_argument("--output", type=Path, default=ROOT / ".scratch/menu-grade")
    parser.add_argument("--fit", type=Path, help="Previous grade-fit.json containing the fixed homography")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(ROOT / ".scratch"):
        raise ValueError("Generated artwork must remain under .scratch")
    args.output.mkdir(parents=True, exist_ok=True)
    raw = decode_texture(args.texture.read_bytes())
    if args.fit:
        if not args.reference or not args.previous:
            parser.error("--fit requires --reference and --previous")
        reference = np.asarray(Image.open(args.reference).convert("RGB"), dtype=np.float32)/255
        parameters = fit(raw, reference, json.loads(args.fit.read_text(encoding="utf-8")))
        parameters["reference_sha256"] = sha256(args.reference)
        parameters["previous_sha256"] = sha256(args.previous)
        args.parameters.write_text(json.dumps(parameters, indent=2)+"\n", encoding="utf-8")
    else:
        parameters = json.loads(args.parameters.read_text(encoding="utf-8"))
    if args.reference and args.previous:
        if sha256(args.reference) != parameters["reference_sha256"] or sha256(args.previous) != parameters["previous_sha256"]:
            raise ValueError("Evidence inputs differ from fitted pins")
        reference = np.asarray(Image.open(args.reference).convert("RGB"), dtype=np.float32)/255
        previous = np.asarray(Image.open(args.previous).convert("RGB"), dtype=np.float32)/255
        print(json.dumps(evidence(raw, reference, previous, parameters, args.output), indent=2))
    else:
        Image.fromarray(pixels(grade(raw, parameters))).save(args.output / "graded-wallpaper.png")


if __name__ == "__main__":
    main()
