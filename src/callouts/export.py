"""Export stills and animations: PNG, GIF, transparent WebM (VP9 alpha), MP4 (H.264)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

from PIL import Image, ImageDraw

from callouts._output import staged_output
from callouts.project import Project, ProjectError
from callouts.render import iter_frame_times, render_frame, render_overlay, resolve_background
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
    bg_source = background if background is not None else project.background
    if is_video(bg_source):
        frames = iter_video_frames(str(bg_source), size, fps or project.fps, len(times))
        for t, bg in zip(times, frames, strict=True):
            base, overlay = render_overlay(project, t, size, bg, supersample, theme)
            if transparent:
                yield _bake(project, base, overlay, bg)
                continue
            base.alpha_composite(overlay)
            yield base
        return
    if transparent:
        effect_bg = resolve_background(project, size, background, transparent=False)
        for t in times:
            if effect_bg is None:
                _, overlay = render_overlay(project, t, size, None, supersample, theme)
                yield overlay
                continue
            base, overlay = render_overlay(project, t, size, effect_bg, supersample, theme)
            yield _bake(project, base, overlay, effect_bg)
        return
    bg = resolve_background(project, size, background, transparent=False)
    for t in times:
        base, overlay = render_overlay(project, t, size, bg, supersample, theme)
        if bg is None:
            yield overlay
            continue
        base.alpha_composite(overlay)
        yield base


def _bake(project: Project, base: Image.Image, overlay: Image.Image, bg: Image.Image) -> Image.Image:
    """Copy pixelate/blur redaction rectangles from the processed base onto the transparent overlay."""
    rects = [c for c in project.callouts if c.type == "redact" and c.get("mode", "bar") in ("pixelate", "blur")]
    if not rects:
        return overlay
    from callouts.render import _convert_units

    w, h = base.size
    mask = Image.new("L", base.size, 0)
    md = ImageDraw.Draw(mask)
    for c in _convert_units(project, rects, w, h):
        x, y, rw, rh = c.get("rect")
        md.rectangle((x - 1, y - 1, x + rw + 1, y + rh + 1), fill=255)
    patch = base.convert("RGBA")
    patch.putalpha(mask)
    patch.alpha_composite(overlay)
    return patch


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
    final = Path(output)
    with staged_output(final) as out:
        t = project.duration * 0.75 if time is None else time
        out_size = size or (project.width, project.height)
        bg_source = background if background is not None else project.background
        if is_video(bg_source) and not transparent:
            index = max(1, int(t * project.fps) + 1)
            bg = list(iter_video_frames(str(bg_source), out_size, project.fps, index))[-1]
            base, overlay = render_overlay(project, t, out_size, bg, supersample, theme)
            base.alpha_composite(overlay)
            frame = base
        elif transparent:
            effect_ref = background if background not in (None, "transparent", "none") else project.background
            effect_bg = None
            if effect_ref not in (None, "transparent", "none"):
                if is_video(effect_ref):
                    index = max(1, int(t * project.fps) + 1)
                    effect_bg = list(iter_video_frames(str(effect_ref), out_size, project.fps, index))[-1]
                else:
                    effect_bg = resolve_background(project, out_size, effect_ref)
            if effect_bg is None:
                frame = render_frame(project, t, out_size, "transparent", True, supersample, theme)
            else:
                base, overlay = render_overlay(project, t, out_size, effect_bg, supersample, theme)
                frame = _bake(project, base, overlay, effect_bg)
        else:
            frame = render_frame(project, t, out_size, background, transparent, supersample, theme)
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
    ffmpeg = require_ffmpeg()
    final = Path(output)
    with staged_output(final) as out:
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
                        "-b:v",
                        "0",
                        "-crf",
                        "24",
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
