"""Exercise the startup state machine and notification queue exported from the built HUD, without a game."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent


def png_frame(stream):
    signature = stream.read(8)
    if not signature:
        return None
    if signature != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Capture did not produce PNG frames")
    chunks = [signature]
    while True:
        header = stream.read(8)
        if len(header) != 8:
            raise EOFError("Truncated PNG header")
        size = struct.unpack(">I", header[:4])[0]
        body = stream.read(size + 4)
        if len(body) != size + 4:
            raise EOFError("Truncated PNG payload")
        chunks.extend((header, body))
        if header[4:] == b"IEND":
            return b"".join(chunks)


def record_startup(db, save, output):
    output.mkdir(parents=True, exist_ok=True)
    frames = output / "frames"
    frames.mkdir(exist_ok=True)
    names = ["Health", "Magica", "Stamina"]
    fields = ["_alpha", "_visible", "_xscale", "_currentframe"]
    operations = [{"op": "get", "path": f"_root.HUDMovieBaseInstance.{name}.{field}"}
                  for name in names for field in fields]
    operations.append({"op": "get", "path": "_root.CurrentTime"})
    command = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-f", "lavfi", "-i",
               "gfxcapture=window_exe=SkyrimSE.exe:max_framerate=15:display_border=1",
               "-vf", "hwdownload,format=bgra,crop=2800:800:0:0", "-fps_mode", "passthrough",
               "-c:v", "png", "-threads", "1", "-compression_level", "1", "-f", "image2pipe", "pipe:1"]
    ready, collect, done, stop = (threading.Event() for _ in range(4))
    samples, errors = [], []
    started = None
    with (output / "ffmpeg.log").open("wb") as log:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)

        def receive():
            nonlocal started
            try:
                while not stop.is_set():
                    data = png_frame(process.stdout)
                    if data is None:
                        break
                    received = time.monotonic()
                    ready.set()
                    if not collect.is_set() or done.is_set():
                        continue
                    if started is None:
                        started = received
                    before = time.monotonic()
                    values = db.call("gfx", {"op": "batch", "menu": "HUD Menu", "ops": operations})
                    after = time.monotonic()
                    index = len(samples)
                    (frames / f"{index:04d}.png").write_bytes(data)
                    bars = {name: {field: values["results"][i * len(fields) + j]
                                   for j, field in enumerate(fields)} for i, name in enumerate(names)}
                    samples.append({"index": index, "captureReceivedMs": (received - started) * 1000,
                                    "stateBeforeMs": (before - started) * 1000,
                                    "stateAfterMs": (after - started) * 1000,
                                    "bars": bars, "hudTime": values["results"][-1]})
                    if received - started >= 5:
                        done.set()
            except Exception as error:
                errors.append(str(error))
            finally:
                if not done.is_set():
                    done.set()

        reader = threading.Thread(target=receive, daemon=True)
        reader.start()
        try:
            if not ready.wait(15):
                raise RuntimeError("Window capture did not produce a frame; see ffmpeg.log")
            load = db.call("game", {"action": "load", "name": save})
            deadline = time.monotonic() + 90
            while True:
                menus = db.call("menu", {"action": "list"})
                state = db.call("inspect", {"kind": "state"})
                if menus.get("messageBoxOpen"):
                    dialog = db.call("menu", {"action": "describe"})
                    if "following content is not present" in dialog.get("bodyText", "") and "Yes" in dialog.get("buttons", []):
                        db.call("menu", {"action": "accept", "index": dialog["buttons"].index("Yes")})
                    else:
                        raise RuntimeError(dialog)
                open_menus = menus.get("openMenus", [])
                if state.get("playerLoaded") and "Main Menu" not in open_menus and not any("Loading" in menu for menu in open_menus):
                    collect.set()
                    break
                if time.monotonic() > deadline:
                    raise TimeoutError("The loading menu did not end")
                time.sleep(0.05)
            if not done.wait(20):
                raise TimeoutError("Five seconds of window frames did not arrive")
        finally:
            if process.poll() is None:
                process.stdin.write(b"q\n")
                process.stdin.flush()
                process.wait(timeout=10)
            stop.set()
            reader.join(timeout=5)
    intervals = [b["captureReceivedMs"] - a["captureReceivedMs"] for a, b in zip(samples, samples[1:])]
    report = {"save": save, "load": load, "command": command, "roiPx": [0, 0, 2800, 800],
              "samples": samples, "errors": errors, "frameCount": len(samples),
              "maxIntervalMs": max(intervals) if intervals else None,
              "meanFps": (len(samples) - 1) * 1000 / samples[-1]["captureReceivedMs"] if len(samples) > 1 else 0}
    (output / "startup.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if errors or len(samples) < 50 or samples[-1]["captureReceivedMs"] < 5000:
        raise AssertionError("Startup capture did not cover five seconds at ten frames per second")
    columns, thumb_w, thumb_h = 5, 560, 160
    cell_h = thumb_h + 32
    sheet = Image.new("RGB", (columns * thumb_w, ((len(samples) + columns - 1) // columns) * cell_h), "#202020")
    draw = ImageDraw.Draw(sheet)
    for i, sample in enumerate(samples):
        with Image.open(frames / f"{sample['index']:04d}.png") as frame:
            thumb = frame.convert("RGB").resize((thumb_w, thumb_h))
        x, y = (i % columns) * thumb_w, (i // columns) * cell_h
        sheet.paste(thumb, (x, y))
        alpha = [sample["bars"][name]["_alpha"].get("value") for name in names]
        draw.text((x + 4, y + thumb_h + 2), f"{sample['captureReceivedMs']:.0f} ms; alpha {alpha}", fill="white")
    sheet.save(output / "contact-sheet.png")
    print(json.dumps({key: value for key, value in report.items() if key not in {"samples", "load"}}, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", default="ClassicSmoke")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.ffdec, args.movie, args.output), indent=2))


if __name__ == "__main__":
    main()
