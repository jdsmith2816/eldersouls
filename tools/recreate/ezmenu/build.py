"""Compile the AS2 menu with FFDec."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

ROOT = Path(__file__).resolve().parent


def tag(code: int, data: bytes = b"") -> bytes:
    size = len(data)
    return struct.pack("<H", code * 64 + min(size, 63)) + (struct.pack("<I", size) if size >= 63 else b"") + data


def shell() -> bytes:
    # Own one-frame 1280x720 AS2 movie. No assets or timeline data from another SWF.
    bits = "10000" + "".join(format(v & 65535, "016b") for v in (0, 25600, 0, 14400))
    rect = int(bits.ljust((len(bits) + 7) // 8 * 8, "0"), 2).to_bytes((len(bits) + 7) // 8, "big")
    body = rect + struct.pack("<HH", 30 * 256, 1)
    body += tag(69, struct.pack("<I", 0)) + tag(12, b"\x07\x00") + tag(1) + tag(0)
    return b"FWS\x08" + struct.pack("<I", len(body) + 8) + body


def check_structure(path: Path) -> dict:
    raw = path.read_bytes()
    assert raw[:3] in (b"FWS", b"CWS"), "Not a SWF"
    body = zlib.decompress(raw[8:]) if raw[:3] == b"CWS" else raw[8:]
    assert len(body) + 8 == struct.unpack_from("<I", raw, 4)[0], "Bad SWF length"
    rect_bytes = (5 + 4 * (body[0] >> 3) + 7) // 8
    rate, frames = struct.unpack_from("<HH", body, rect_bytes)
    pos = rect_bytes + 4
    tags = []
    actions = b""
    while pos < len(body):
        header = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        code, size = header >> 6, header & 63
        if size == 63:
            size = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        data = body[pos:pos+size]
        assert len(data) == size, "Truncated tag"
        pos += size
        tags.append(code)
        if code == 12:
            actions += data
        if code == 69:
            assert not (struct.unpack("<I", data)[0] & 8), "AS3 is not supported by Skyrim"
        if code == 0:
            break
    assert pos == len(body), "Trailing SWF data"
    assert tags.count(1) == frames == 1 and rate == 7680, "Wrong timeline"
    assert set(tags) <= {0, 1, 12, 69}, "Unexpected embedded asset or import"
    assert actions, "No AS2 actions"
    symbols = ["DialogueMenu_mc", "InitExtensions", "SetPlatform", "call", "respond", "TopicClicked", "SkipText", "CloseMenu", "FadeDone", "dialoguemenu.cfg", "$EverywhereFont"]
    symbols += ["Cancel", "ShowDialogueText", "HideDialogueText", "PopulateDialogueList", "ShowDialogueList", "StartHideMenu", "SetSpeakerName", "NotifyVoiceReady", "AdjustForPALSD", "SetButtonMapping"]
    for symbol in symbols:
        assert symbol.encode() + b"\0" in actions, f"Missing compiled symbol {symbol}"
    return {"sha256": hashlib.sha256(raw).hexdigest(), "version": raw[3], "tags": tags, "frames": frames, "symbols": symbols}


def compile_menu(ffdec: Path, output: Path, export: Path | None = None) -> dict:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ezmenu-") as tmp:
        work = Path(tmp)
        seed = work / "shell.swf"
        seed.write_bytes(shell())
        scripts = work / "scripts" / "frame_1"
        scripts.mkdir(parents=True)
        shutil.copyfile(ROOT / "src" / "DialogueMenu.as", scripts / "DoAction.as")
        command = ["java", "-jar", str(ffdec.resolve()), "-onerror", "abort"]
        subprocess.run(command + ["-importScript", str(seed), str(output.resolve()), str(scripts.parent)], check=True)
        result = check_structure(output)
        if export is not None:
            export.mkdir(parents=True, exist_ok=True)
            subprocess.run(command + ["-export", "script", str(export.resolve()), str(output.resolve())], check=True)
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True, help="FFDec 26.6.0 ffdec.jar")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "Interface" / "dialoguemenu.swf")
    parser.add_argument("--export", type=Path, help="Export compiled AS2 for verify.cjs")
    args = parser.parse_args()
    print(compile_menu(args.ffdec, args.out, args.export))


if __name__ == "__main__":
    main()
