"""Build main-menu placement presets from Skyrim 1.6.1170's pinned movie.

Only the root frame action changes. Original font, input, prompt, submenu and
animation tag bytes are retained. The vanilla movie has no ES splash clips.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "reconstruct"))
from paths import MO2, ROOT

from wjlib import BsaReader

SOURCE = "Skyrim - Interface.bsa:interface/startmenu.swf"
SOURCE_SHA256 = "e5984d6ef77d0d68ed28141096fcbed625957188012dfdc20d90e0c54fefb2b1"
FFDEC_SHA256 = "3264614caee99326be4cd3c5b84011a25ed6e6751838a16f783c8ceeda3c3d91"
FFDEC_LIB_SHA256 = "298ac660e52e38ced319892c08f45f43f7329ca4dc16769b2b6e88468c0665d0"
PRESETS = {"stock": None, "bottom-center": (0.35, 0.77, 0.30, 0.20),
           "left-column": (0.06, 0.52, 0.25, 0.40)}
DEFAULT_OUTPUT = ROOT / ".scratch/menu-swf"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def movie_parts(data: bytes) -> tuple[bytes, list[tuple[int, bytes, bytes]]]:
    if data[:3] == b"CWS":
        data = data[:8] + zlib.decompress(data[8:])
    elif data[:3] != b"FWS":
        raise ValueError("Expected a compressed or uncompressed SWF")
    if len(data) != struct.unpack_from("<I", data, 4)[0]:
        raise ValueError("SWF size differs from its header")
    bits = data[8] >> 3
    offset = 8 + (5 + 4 * bits + 7) // 8 + 4
    header = data[8:offset]
    tags = []
    while offset < len(data):
        start = offset
        value = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        code, size = value >> 6, value & 63
        if size == 63:
            size = struct.unpack_from("<I", data, offset)[0]
            offset += 4
        payload = data[offset:offset + size]
        if len(payload) != size:
            raise ValueError("Truncated SWF tag")
        offset += size
        tags.append((code, payload, data[start:offset]))
    if not tags or tags[-1][0] != 0:
        raise ValueError("Missing SWF end tag")
    return header, tags


def fade_timing(value: str) -> tuple[float, float]:
    try:
        hold, fade = map(float, value.split(","))
    except ValueError as error:
        raise argparse.ArgumentTypeError("Use HOLD,FADE in seconds") from error
    if not math.isfinite(hold) or not math.isfinite(fade) or hold < 0 or fade <= 0:
        raise argparse.ArgumentTypeError("HOLD must be nonnegative and FADE must be positive and finite")
    return hold, fade


def positive_seconds(value: str) -> float:
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("Seconds must be positive and finite")
    return seconds


def panel_frames(xml: Path) -> list[list[float]]:
    sprite = ET.parse(xml).getroot().find(".//item[@spriteId='590']")
    if sprite is None:
        raise ValueError("The pinned main-menu timeline is absent")
    names = ("ConfirmPanel_mc", "SaveLoadPanel_mc", "ButtonRect", "SaveLoadConfirmText")
    depths = {}
    positions = [0.0, 0.0, 100.0] * len(names)
    frames = []
    for tag in sprite.find("subTags"):
        if tag.get("name") in names:
            depths[tag.get("depth")] = names.index(tag.get("name"))
        if tag.get("depth") in depths:
            index = depths[tag.get("depth")] * 3
            matrix = tag.find("matrix")
            if matrix is not None:
                positions[index:index + 2] = [int(matrix.get(axis)) / 20
                                            for axis in ("translateX", "translateY")]
            color = tag.find("colorTransform")
            if color is not None:
                multiplier = int(color.get("alphaMultTerm")) if color.get("hasMultTerms") == "true" else 256
                positions[index + 2] = multiplier * 100 / 256
        if tag.get("type") == "ShowFrameTag":
            frames.append(positions.copy())
    if len(depths) != len(names) or len(frames) != int(sprite.get("frameCount")):
        raise ValueError("The pinned page animation structure changed")
    return frames


def patch_script(text: str, preset: str, fade_in: tuple[float, float] | None,
                 wait_for_ready: bool, ready_timeout: float, hide_disabled_creations: bool,
                 frames: list[list[float]], hide_bethesda_logo: bool, page_layout: str) -> str:
    calls = []
    if hide_disabled_creations:
        text += "\n" + (HERE / "Entries.as.inc").read_text(encoding="utf-8")
        calls.append("ESUIFilterEntries();")
    if hide_bethesda_logo:
        text += "\n" + (HERE / "Corner.as.inc").read_text(encoding="utf-8")
        calls.append("ESUIHideBethesdaLogo();")
    if preset != "stock":
        x, y, width, height = PRESETS[preset]
        layout = (HERE / "Placement.as.inc").read_text(encoding="utf-8")
        for key, value in (("LEFT", x), ("TOP", y), ("WIDTH", width), ("HEIGHT", height)):
            layout = layout.replace("@" + key + "@", str(value))
        text += "\n" + layout
        calls.append("ESUILayoutMenu();")
        panels = (HERE / "Panels.as.inc").read_text(encoding="utf-8")
        text += "\n" + panels.replace("@PANEL_FRAMES@", json.dumps(frames, separators=(",", ":")))
        calls.append("ESUILayoutPanels();")
        if page_layout == "in-place":
            text += "\n" + (HERE / "InPlace.as.inc").read_text(encoding="utf-8")
            calls.append("ESUILayoutInPlace();")
    if fade_in is not None:
        fade = (HERE / "Fade.as.inc").read_text(encoding="utf-8")
        fade = fade.replace("@HOLD_MS@", str(fade_in[0] * 1000)).replace("@FADE_MS@", str(fade_in[1] * 1000))
        fade = fade.replace("@START@", "undefined" if wait_for_ready else "getTimer()")
        fade = fade.replace("@READY_TIMEOUT_MS@", str(ready_timeout * 1000))
        text += "\n" + fade
        calls.append("ESUIFade();")
    if calls:
        text += "\nvar ESUIFrameDriver = createEmptyMovieClip(\"ESUIFrameDriver\",1047990);\n"
        text += "ESUIFrameDriver.enabled = ESUIFrameDriver.tabEnabled = false;\n"
        text += "ESUIFrameDriver.onEnterFrame = function()\n{\n   " + "\n   ".join("_root." + call for call in calls) + "\n};\n"
    return text


def compose(source: bytes, imported: bytes) -> tuple[bytes, dict]:
    header, original = movie_parts(source)
    new_header, patched = movie_parts(imported)
    if header != new_header or [t[0] for t in original] != [t[0] for t in patched]:
        raise ValueError("FFDec changed the movie header or root tag structure")
    actions = [t for t in patched if t[0] == 12]
    if len(actions) != 1 or sum(t[0] == 12 for t in original) != 1:
        raise ValueError("Expected exactly one root frame action")
    kept = []
    for code, _, raw in original:
        kept.append(actions[0][2] if code == 12 else raw)
    body = header + b"".join(kept)
    result = b"CWS" + source[3:4] + struct.pack("<I", len(body) + 8) + zlib.compress(body, 9)
    _, output_tags = movie_parts(result)
    expected = [tag for tag in original if tag[0] != 12]
    actual = [tag for tag in output_tags if tag[0] != 12]
    if expected != actual:
        raise ValueError("Non-root script or artwork changed")
    return result, {"unchangedRetainedTags": len(expected), "changedRootAction": True}


def build(ffdec: Path | None, preset: str, no_splash: bool, output: Path, source: Path | None,
          fade_in: tuple[float, float] | None = None, wait_for_ready: bool = False,
          ready_timeout: float = 20, hide_disabled_creations: bool | None = None,
          hide_bethesda_logo: bool | None = None, page_layout: str = "left-dock") -> dict:
    if preset == "stock" and page_layout != "left-dock":
        raise ValueError("A page layout requires a non-stock placement preset")
    if wait_for_ready and fade_in is None:
        raise ValueError("--wait-for-ready requires --fade-in")
    if hide_disabled_creations is None:
        hide_disabled_creations = preset != "stock"
    if hide_bethesda_logo is None:
        hide_bethesda_logo = preset != "stock"
    if source is None:
        archive = BsaReader(MO2 / "Stock Game/Data/Skyrim - Interface.bsa")
        try:
            data = archive.read("interface/startmenu.swf")
        finally:
            archive.close()
    else:
        data = source.read_bytes()
    if digest(data) != SOURCE_SHA256:
        raise ValueError("Vanilla startmenu.swf differs from the pinned input; rebase before building")
    output = output.resolve()
    if not output.is_relative_to(DEFAULT_OUTPUT.resolve()):
        raise ValueError("Generated movies must stay beneath .scratch/menu-swf")
    output.mkdir(parents=True, exist_ok=True)
    movie = output / "interface/startmenu.swf"
    movie.parent.mkdir(parents=True, exist_ok=True)
    evidence = {"bitIdentical": True}
    if preset == "stock" and fade_in is None and not hide_disabled_creations and not hide_bethesda_logo:
        result = data
    else:
        if ffdec is None:
            raise ValueError("--ffdec is required for a changed movie")
        if digest(ffdec.read_bytes()) != FFDEC_SHA256 or digest((ffdec.parent / "lib/ffdec_lib.jar").read_bytes()) != FFDEC_LIB_SHA256:
            raise ValueError("Use the pinned FFDec 20.1.0 jar and library")
        command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-config", "parallelSpeedUp=0", "-onerror", "abort"]
        logs = []
        def run(*args: str) -> None:
            completed = subprocess.run(command + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace")
            logs.append(completed.stdout + completed.stderr)
            (output / "build.log").write_text("\n".join(logs), encoding="utf-8")
            completed.check_returncode()
        with tempfile.TemporaryDirectory(prefix="es-startmenu-") as temporary:
            work = Path(temporary)
            original = work / "input.swf"
            original.write_bytes(data)
            run("-export", "script", str(work / "export"), str(original))
            name = "frame_1/DoAction.as"
            text = (work / "export/scripts" / name).read_text(encoding="utf-8")
            frames = []
            if preset != "stock":
                run("-swf2xml", str(original), str(work / "input.xml"))
                frames = panel_frames(work / "input.xml")
            imported = work / "import" / name
            imported.parent.mkdir(parents=True)
            imported.write_text(patch_script(text, preset, fade_in, wait_for_ready, ready_timeout,
                                             hide_disabled_creations, frames, hide_bethesda_logo, page_layout), encoding="utf-8", newline="\n")
            run("-importScript", str(original), str(work / "patched.swf"), str(work / "import"))
            result, evidence = compose(data, (work / "patched.swf").read_bytes())
    movie.write_bytes(result)
    audit = {"source": SOURCE, "sourceSha256": SOURCE_SHA256, "preset": preset,
             "band": PRESETS[preset], "noSplashRequested": no_splash, "splashClipsPresent": False, "sha256": digest(result),
             "fadeInSeconds": fade_in, "waitForReady": wait_for_ready, "readyTimeoutSeconds": ready_timeout,
             "hideDisabledCreations": hide_disabled_creations,
             "hideBethesdaLogo": hide_bethesda_logo,
             "pageLayout": page_layout if preset != "stock" else "stock",
             "pagePanelReference": ("viewport" if page_layout == "in-place" else "central-16:9") if preset != "stock" else None,
             "pagePanelCenterX": (0.5 if page_layout == "in-place" else 0.125) if preset != "stock" else None,
             "pagePanelMaxWidth": 0.21 if preset != "stock" and page_layout == "left-dock" else None,
             "pageBackingMaxLogicalWidth": 480 if preset != "stock" and page_layout == "in-place" else None,
             "preservation": evidence, "output": str(movie.relative_to(ROOT))}
    (output / "audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path)
    parser.add_argument("--preset", choices=PRESETS, default="stock")
    parser.add_argument("--page-layout", choices=("left-dock", "in-place"), default="left-dock",
                        help="Dock pages at the left, or center them above a dimmed main list")
    parser.add_argument("--no-splash", action="store_true", help="The vanilla movie has no ES splash clips; output is unchanged by this flag")
    parser.add_argument("--fade-in", type=fade_timing, metavar="HOLD,FADE", help="Hold black, then fade the scene and UI in; seconds, off by default")
    parser.add_argument("--wait-for-ready", action="store_true", help="Hold black until ESMenuReady or the bounded timeout")
    parser.add_argument("--ready-timeout", type=positive_seconds, default=20, help="Missing-DLL fallback seconds; ENB-pending extends this to at least 120")
    parser.add_argument("--hide-disabled-creations", action=argparse.BooleanOptionalAction, default=None,
                        help="Hide only a disabled Creations entry; defaults on for diorama presets and off for stock")
    parser.add_argument("--hide-bethesda-logo", action=argparse.BooleanOptionalAction, default=None,
                        help="Hide the Bethesda corner clip; defaults on for diorama presets and off for stock")
    parser.add_argument("--input", type=Path, help="An exported vanilla movie; otherwise read the selected instance's game archive")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.wait_for_ready and args.fade_in is None:
        parser.error("--wait-for-ready requires --fade-in")
    suffix = "-fade-" + "-".join(map(str, args.fade_in)) if args.fade_in else ""
    if args.page_layout != "left-dock":
        suffix += "-" + args.page_layout
    if args.wait_for_ready:
        suffix += "-ready"
    output = args.output or DEFAULT_OUTPUT / (args.preset + ("-no-splash" if args.no_splash else "") + suffix)
    print(json.dumps(build(args.ffdec, args.preset, args.no_splash, output, args.input,
                           args.fade_in, args.wait_for_ready, args.ready_timeout, args.hide_disabled_creations,
                           args.hide_bethesda_logo, args.page_layout), indent=2))


if __name__ == "__main__":
    main()
