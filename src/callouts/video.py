"""Background video decoding through FFmpeg."""

from __future__ import annotations

import json
import shutil
import subprocess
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
    vf = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    proc = subprocess.Popen(
        [ffmpeg, "-v", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    frame_bytes = w * h * 3
    last: Image.Image | None = None
    try:
        assert proc.stdout is not None
        for _ in range(count):
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                if last is None:
                    raise VideoError(f"Could not decode any frame from {path}")
                yield last.copy()
                continue
            last = Image.frombytes("RGB", (w, h), buf).convert("RGBA")
            yield last.copy()
    finally:
        if proc.stdout:
            proc.stdout.close()
        proc.kill()
        proc.wait()
