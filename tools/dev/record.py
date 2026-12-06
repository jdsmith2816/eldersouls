"""Record a verified Skyrim window and only that process tree's audio."""
from __future__ import annotations

import argparse
import ctypes
from contextlib import ExitStack, contextmanager
from ctypes import wintypes
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
MIN_MEAN_DB = -55.0


def executable(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is required on PATH")
    return path


def build_audio_helper() -> Path:
    build = ROOT / ".scratch/process-audio"
    subprocess.run([executable("cmake"), "-S", str(Path(__file__).with_name("process-audio")),
                    "-B", str(build), "-G", "Visual Studio 17 2022", "-A", "x64"], check=True)
    subprocess.run([executable("cmake"), "--build", str(build), "--config", "Release"], check=True)
    return build / "Release/process-audio.exe"


def check_audio(path: Path) -> dict:
    probe = subprocess.run([executable("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(path)],
                           capture_output=True, text=True, check=True)
    streams = json.loads(probe.stdout)["streams"]
    audio = [stream for stream in streams if stream["codec_type"] == "audio"]
    video = [stream for stream in streams if stream["codec_type"] == "video"]
    if len(audio) != 1 or len(video) != 1:
        raise RuntimeError("Capture must have exactly one audio stream and one video stream")
    if audio[0]["codec_name"] != "aac":
        raise RuntimeError("Capture audio must be AAC")
    audio_end = float(audio[0]["start_time"]) + float(audio[0]["duration"])
    video_end = float(video[0]["start_time"]) + float(video[0]["duration"])
    if abs(audio_end - video_end) > 0.1 or abs(float(audio[0]["start_time"])) > 0.05:
        raise RuntimeError("Capture audio and video timestamps do not cover the same clip")
    levels = subprocess.run([executable("ffmpeg"), "-hide_banner", "-i", str(path), "-map", "0:a:0",
                             "-af", "volumedetect", "-f", "null", "-"],
                            capture_output=True, text=True, check=True)
    match = re.search(r"mean_volume:\s*(-?[\d.]+|[-+]?inf) dB", levels.stderr)
    if not match:
        raise RuntimeError("ffmpeg did not report an audio level")
    mean_db = float(match[1])
    result = {"codec": "aac", "meanDb": mean_db, "minimumMeanDb": MIN_MEAN_DB,
              "audioSeconds": float(audio[0]["duration"]), "videoSeconds": float(video[0]["duration"]),
              "passed": math.isfinite(mean_db) and mean_db > MIN_MEAN_DB}
    if not result["passed"]:
        raise RuntimeError(f"Capture audio is silent or below {MIN_MEAN_DB} dBFS: {mean_db} dBFS")
    return result


@contextmanager
def game_audio(pid: int):
    from pycaw.pycaw import AudioUtilities

    sessions = [session for session in AudioUtilities.GetAllSessions() if session.ProcessId == pid]
    if not sessions:
        raise RuntimeError(f"No Windows audio session for game PID {pid}")
    previous = [(session.SimpleAudioVolume, session.SimpleAudioVolume.GetMute()) for session in sessions]
    try:
        for volume, muted in previous:
            if muted:
                volume.SetMute(0, None)
        yield [{"wasMuted": bool(muted), "volume": volume.GetMasterVolume()} for volume, muted in previous]
    finally:
        for volume, muted in previous:
            volume.SetMute(muted, None)


def find_window(expected: Path, timeout: float = 300) -> tuple[int, int]:
    import psutil

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback, wintypes.LPARAM]
    deadline = time.monotonic() + timeout
    while True:
        pids = {process.pid for process in psutil.process_iter(["pid", "exe"])
                if process.info["exe"] and Path(process.info["exe"]).resolve() == expected}
        found = []

        @callback
        def visit(hwnd, _):
            owner = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            title = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(hwnd, title, len(title))
            if owner.value in pids and title.value == "Skyrim Special Edition":
                found.append((hwnd, owner.value))
            return True

        user.EnumWindows(visit, 0)
        if len(found) > 1:
            raise RuntimeError("Multiple windows match the game executable")
        if found:
            return found[0]
        if time.monotonic() >= deadline:
            raise RuntimeError(f"No Skyrim window for {expected}")
        time.sleep(0.05)


def record(args, helper: Path) -> dict:
    import psutil
    from windows_capture import WindowsCapture, Frame, InternalCaptureControl

    expected = (ROOT / ("MO2/Stock Game/SkyrimSE.exe" if args.main
                        else f"lanes/{args.lane}/Game/SkyrimSE.exe")).resolve()
    hwnd, pid = find_window(expected)
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE, never foreground input.
    if args.show_only:
        return {"shown": hwnd, "pid": pid}
    modules = [{"path": module.path} for module in psutil.Process(pid).memory_maps()
               if Path(module.path).name.lower() in {"d3d11.dll", "skyrimse.exe",
                   "eldersoulswatermaterialfix.dll", "eldersoulsvmwatch.dll"}]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    target = args.output_dir / f"{args.name}.mp4"
    metadata = {"file": target.name, "hwnd": hwnd, "pid": pid, "exe": str(expected),
                "modules": modules, "fps": args.fps, "audioSource": "process-loopback-include-target-tree"}
    with tempfile.TemporaryDirectory(prefix="record-", dir=args.output_dir) as temporary, ExitStack() as capture_scope:
        directory = Path(temporary)
        with (directory / "audio.log").open("w+") as audio_log:
            audio = subprocess.Popen([str(helper), str(pid), str(directory / "audio.wav")],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=audio_log, text=True)
            video = None
            control = None
            first = None
            count = 0
            error = []
            last = None
            done = threading.Event()
            try:
                line = audio.stdout.readline()
                if not line:
                    audio_log.seek(0)
                    raise RuntimeError(f"Process audio startup failed: {audio_log.read()}")
                ready = json.loads(line)
                metadata["audioStartQpcSeconds"] = ready["startedQpcSeconds"]
                video = subprocess.Popen([executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "rawvideo", "-pixel_format", "bgr24", "-video_size", f"{args.width}x{args.height}",
                    "-framerate", str(args.fps), "-i", "pipe:0", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "18", "-pix_fmt", "yuv420p", str(directory / "video.mp4")], stdin=subprocess.PIPE)
                capture = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=hwnd,
                                         minimum_update_interval=16)

                @capture.event
                def on_frame_arrived(frame: Frame, frame_control: InternalCaptureControl):
                    nonlocal first, count, last
                    try:
                        stamp = frame.timespan / 10000000.0
                        if abs(stamp - time.perf_counter()) > 10:
                            raise RuntimeError("WGC frame timestamp does not match QPC in 100 ns units")
                        if first is None:
                            first = stamp
                            metadata["firstFrameUnix"] = time.time()
                        pixels = frame.convert_to_bgr().frame_buffer
                        if pixels.shape[:2] != (args.height, args.width):
                            raise RuntimeError(f"Frame shape {pixels.shape} does not match requested dimensions")
                        desired = min(int((stamp - first) * args.fps) + 1, math.ceil(args.seconds * args.fps))
                        data = pixels.tobytes()
                        while count < desired:
                            video.stdin.write(data)
                            count += 1
                        if args.still:
                            last = pixels.copy()
                        if count >= math.ceil(args.seconds * args.fps):
                            frame_control.stop()
                            done.set()
                    except Exception as failure:
                        error.append(str(failure))
                        frame_control.stop()
                        done.set()

                @capture.event
                def on_closed():
                    done.set()

                metadata["audioSessions"] = capture_scope.enter_context(game_audio(pid))
                control = capture.start_free_threaded()
                if not done.wait(args.seconds + 45):
                    raise RuntimeError("Video capture timed out")
                capture_scope.close()
                control.stop()
                if error:
                    raise RuntimeError(error[0])
                control = None
                audio_output, _ = audio.communicate(timeout=15)
                video.stdin.close()
                if video.wait(timeout=30):
                    raise RuntimeError("Video encoder failed")
                video = None
                audio_log.seek(0)
                if audio.returncode:
                    raise RuntimeError(f"Process audio failed: {audio_log.read()}")
                metadata["audioPackets"] = json.loads(audio_output)
                if count < math.ceil(args.seconds * args.fps) or first is None:
                    raise RuntimeError("Window closed before the requested capture completed")
                offset = first - ready["startedQpcSeconds"]
                if offset < 0:
                    raise RuntimeError("Video frame predates audio capture")
                duration = count / args.fps
                subprocess.run([executable("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(directory / "video.mp4"), "-ss", f"{offset:.9f}", "-i", str(directory / "audio.wav"),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-af", "apad", "-t", str(duration), "-movflags", "+faststart", str(target)], check=True)
                metadata.update(frames=count, seconds=duration, encoderExit=0, shapeErrors=[],
                                videoStartQpcSeconds=first, audioTrimSeconds=offset, audioCheck=check_audio(target))
                if args.still and last is not None:
                    import cv2
                    if not cv2.imwrite(str(args.output_dir / f"{args.name}-native.png"), last):
                        raise RuntimeError("Cannot write still frame")
            finally:
                capture_scope.close()
                if control is not None:
                    control.stop()
                if video is not None:
                    video.kill()
                    video.wait()
                if audio.poll() is None:
                    audio.kill()
                    audio.wait()
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?")
    parser.add_argument("--check", type=Path, help="Reject missing, silent, non-AAC, or unaligned audio")
    parser.add_argument("--build-helper", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".scratch/captures")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--seconds", type=float, default=50)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--main", action="store_true")
    parser.add_argument("--lane", default="flat")
    parser.add_argument("--still", action="store_true")
    parser.add_argument("--show-only", action="store_true")
    args = parser.parse_args()
    if args.check:
        print(json.dumps(check_audio(args.check), indent=2))
        return
    helper = build_audio_helper()
    if args.build_helper:
        print(helper)
        return
    if not args.name or Path(args.name).name != args.name:
        parser.error("name must be a file stem")
    if args.seconds <= 0 or args.fps <= 0 or args.width <= 0 or args.height <= 0:
        parser.error("seconds, fps, width, and height must be positive")
    result = record(args, helper)
    if not args.show_only:
        (args.output_dir / f"{args.name}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
