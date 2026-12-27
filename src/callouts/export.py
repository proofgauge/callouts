"""Export stills and animations: PNG, GIF, transparent WebM (VP9 alpha), MP4 (H.264)."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path

from PIL import Image

from callouts._output import check_destination, staged_output
from callouts.project import Project, ProjectError
from callouts.render import _compose_frame, background_source, iter_frame_times, render_frame, resolve_background
from callouts.video import VideoError, is_video, iter_video_frames

FORMATS = ("png", "gif", "webm", "mp4")


class ExportError(RuntimeError):
    pass


def require_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise ExportError("FFmpeg was not found on PATH. Install FFmpeg to export GIF, WebM or MP4.")
    return path


def format_for(output: str | Path, explicit: str | None = None) -> str:
    fmt = explicit.lower() if explicit else Path(output).suffix.lower().lstrip(".")
    if fmt not in FORMATS:
        raise ExportError(f"Unsupported output format {fmt!r}. Use png, gif, webm, or mp4.")
    return fmt


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ExportError(proc.stderr.strip()[-2000:] or "FFmpeg failed")


def iter_composited_frames(
    project: Project,
    size: tuple[int, int],
    background: str | Path | None = None,
    transparent: bool = False,
    supersample: int = 2,
    theme: str | None = None,
    fps: int | None = None,
) -> Iterator[Image.Image]:
    times = iter_frame_times(project, fps)
    bg_source = background_source(project, background, transparent=transparent)
    if is_video(bg_source):
        frames = iter_video_frames(str(bg_source), size, fps or project.fps, len(times))
        for t, bg in zip(times, frames, strict=True):
            yield _compose_frame(project, t, size, bg, transparent, supersample, theme)
        return
    bg = resolve_background(project, size, background, transparent=transparent)
    for t in times:
        yield _compose_frame(project, t, size, bg, transparent, supersample, theme)


def _video_still(path: str | Path, size: tuple[int, int], fps: int, t: float) -> Image.Image:
    # Exact frame boundaries such as 1.16 s at 25 fps can land one ULP below an integer.
    frame_at = math.nextafter(t * fps, math.inf)
    if not math.isfinite(frame_at):
        raise ProjectError("Background frame time is out of range")
    count = int(frame_at) + 1
    # Exhaust the decoder to surface late errors without retaining the full prefix.
    last = deque(iter_video_frames(path, size, fps, count), maxlen=1)
    if not last:
        raise VideoError("The video background has no frames")
    return last[0]


def _check_output(
    project: Project, output: str | Path, background: str | Path | None
) -> tuple[Path, Callable[[Path], None]]:
    """Protect the loaded recipe and original and selected backgrounds, including aliases."""
    destination = Path(output)

    def protect(target: Path) -> None:
        if not target.is_file():
            return
        inputs = [project.source_path, background_source(project)]
        if background is not None:
            inputs.append(background_source(project, background))
        for source in inputs:
            if isinstance(source, Path) and source.is_file() and target.samefile(source):
                raise ExportError(f"Choose an output different from the project and its inputs: {destination}")

    check_destination(destination, protect)
    return destination, protect


def export_png(
    project: Project,
    output: str | Path,
    time: float | None = None,
    size: tuple[int, int] | None = None,
    background: str | Path | None = None,
    transparent: bool = False,
    supersample: int = 2,
    theme: str | None = None,
) -> Path:
    final, protect = _check_output(project, output, background)
    with staged_output(final, protect) as out:
        t = project.duration * 0.75 if time is None else time
        if not math.isfinite(t) or t < 0:
            raise ProjectError("PNG time must be finite and nonnegative")
        out_size = size or (project.width, project.height)
        source = background_source(project, background, transparent=transparent)
        reference: str | Path | Image.Image | None = source
        if source is not None and is_video(source):
            reference = _video_still(source, out_size, project.fps, t)
        frame = render_frame(project, t, out_size, reference, transparent, supersample, theme)
        frame.save(out, format="PNG")
        return final


def _write_frames(frames: Iterator[Image.Image], directory: Path) -> int:
    n = 0
    for i, frame in enumerate(frames):
        frame.save(directory / f"frame_{i:05d}.png", format="PNG")
        n += 1
    return n


def export_animation(
    project: Project,
    output: str | Path,
    fmt: str,
    size: tuple[int, int] | None = None,
    background: str | Path | None = None,
    transparent: bool = False,
    supersample: int = 2,
    theme: str | None = None,
    fps: int | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    final, protect = _check_output(project, output, background)
    ffmpeg = require_ffmpeg()
    with staged_output(final, protect) as out:
        out_size = size or (project.width, project.height)
        rate = fps or project.fps
        if fmt == "webm":
            transparent = True
        with tempfile.TemporaryDirectory(prefix="callouts-") as tmp:
            root = Path(tmp)
            total = len(iter_frame_times(project, rate))

            def gen() -> Iterator[Image.Image]:
                for i, frame in enumerate(
                    iter_composited_frames(project, out_size, background, transparent, supersample, theme, rate)
                ):
                    if progress:
                        progress(i + 1, total)
                    yield frame

            _write_frames(gen(), root)
            pattern = str(root / "frame_%05d.png")
            if fmt == "gif":
                palette = str(root / "palette.png")
                _run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-framerate",
                        str(rate),
                        "-i",
                        pattern,
                        "-vf",
                        "palettegen=stats_mode=diff",
                        palette,
                    ]
                )
                _run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-framerate",
                        str(rate),
                        "-i",
                        pattern,
                        "-i",
                        palette,
                        "-lavfi",
                        "paletteuse=dither=sierra2_4a:diff_mode=rectangle",
                        "-loop",
                        "0",
                        str(out),
                    ]
                )
            elif fmt == "webm":
                _run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-framerate",
                        str(rate),
                        "-i",
                        pattern,
                        "-c:v",
                        "libvpx-vp9",
                        "-pix_fmt",
                        "yuva420p",
                        # Preserve the alpha plane even along moving, non-block-aligned edges.
                        "-lossless",
                        "1",
                        "-auto-alt-ref",
                        "0",
                        "-metadata:s:v:0",
                        "alpha_mode=1",
                        str(out),
                    ]
                )
            elif fmt == "mp4":
                _run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-framerate",
                        str(rate),
                        "-i",
                        pattern,
                        "-vf",
                        "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-crf",
                        "17",
                        "-preset",
                        "medium",
                        "-movflags",
                        "+faststart",
                        str(out),
                    ]
                )
            else:
                raise ExportError(f"Unsupported animation format {fmt!r}")
        return final


def export(
    project: Project,
    output: str | Path,
    fmt: str | None = None,
    **kwargs,
) -> Path:
    kind = format_for(output, fmt)
    try:
        if kind == "png":
            kwargs.pop("fps", None)
            kwargs.pop("progress", None)
            return export_png(project, output, **kwargs)
        kwargs.pop("time", None)
        return export_animation(project, output, kind, **kwargs)
    except (ProjectError, VideoError) as exc:
        raise ExportError(str(exc)) from exc
