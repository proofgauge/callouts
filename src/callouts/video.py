"""Background video decoding through FFmpeg."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

from PIL import Image

VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


class VideoError(RuntimeError):
    pass


def is_video(path: str | Path | None) -> bool:
    return path is not None and Path(str(path)).suffix.lower() in VIDEO_SUFFIXES


def probe_video(path: str | Path) -> dict[str, float]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise VideoError("ffprobe was not found on PATH")
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate:format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise VideoError(proc.stderr.strip() or "ffprobe failed")
    info = json.loads(proc.stdout)
    stream = info["streams"][0]
    num, _, den = stream.get("r_frame_rate", "30/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": fps,
        "duration": float(info.get("format", {}).get("duration", 0.0) or 0.0),
    }


def iter_video_frames(path: str | Path, size: tuple[int, int], fps: float, count: int) -> Iterator[Image.Image]:
    """Yield ``count`` frames scaled with cover-fit to ``size`` at ``fps``; holds last frame."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise VideoError("FFmpeg was not found on PATH")
    w, h = size
    if w <= 0 or h <= 0 or not math.isfinite(fps) or fps <= 0 or count < 0:
        raise ValueError("Invalid background dimensions, frame rate or count")
    if not count:
        return
    vf = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    cmd = [
        ffmpeg, "-v", "error", "-xerror", "-i", str(path), "-vf", vf,
        "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    frame_bytes = w * h * 3
    last: Image.Image | None = None
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors)
        assert proc.stdout is not None
        try:
            decoded = 0
            while decoded < count:
                buf = proc.stdout.read(frame_bytes)
                if not buf:
                    break
                if len(buf) != frame_bytes:
                    raise VideoError(f"Incomplete background frame {decoded + 1} from {path}")
                last = Image.frombytes("RGB", (w, h), buf).convert("RGBA")
                decoded += 1
                yield last.copy()
            if proc.wait():
                errors.seek(max(0, errors.seek(0, 2) - 2048))
                detail = errors.read().decode("utf-8", "replace")
                raise VideoError(f"Could not decode background {path}: {detail}")
            if last is None:
                raise VideoError(f"Could not decode any frame from {path}")
            # A clean early EOF is a short clip. Decoder errors must never
            # turn into a plausible frozen background.
            for _ in range(decoded, count):
                yield last.copy()
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.wait()
