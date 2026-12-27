"""Frame rendering: background preparation, supersampled callout compositing."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps

from callouts.color import parse_color
from callouts.draw import new_layer
from callouts.primitives import RENDERERS, Ctx, render_redact, timing_for
from callouts.project import Callout, Project, ProjectError, uses_pixels
from callouts.samples import generate_sample, list_samples
from callouts.themes import get_theme, theme_with_accent

CHECKER = ((214, 214, 214), (168, 168, 168))


def cover_fit(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(image.convert("RGBA"), size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))


def checkerboard(size: tuple[int, int], cell: int = 24) -> Image.Image:
    import numpy as np

    w, h = size
    ys, xs = np.mgrid[0:h, 0:w]
    idx = ((xs // cell) + (ys // cell)) % 2
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 3] = 255
    for c in range(3):
        arr[..., c] = np.where(idx == 0, CHECKER[0][c], CHECKER[1][c])
    return Image.fromarray(arr, "RGBA")


@lru_cache(maxsize=16)
def _sample_cached(name: str, width: int, height: int) -> Image.Image:
    return generate_sample(name, width, height).convert("RGBA")


def background_source(
    project: Project, override: str | Path | None = None, *, transparent: bool = False
) -> str | Path | None:
    """Prefer the project directory for declared assets and the caller's directory for overrides."""
    if transparent and override in ("transparent", "none"):
        override = None
    value = override if override is not None else project.background
    if value is None:
        return None
    text = str(value)
    if text in ("transparent", "none") or text.startswith(("color:", "sample:")) or text in list_samples():
        return text
    path = Path(value)
    if not path.is_absolute() and project.base_dir is not None:
        relative = project.base_dir / path
        if (override is None and relative.is_file()) or not path.is_file():
            return relative
    return path


def resolve_background(
    project: Project,
    size: tuple[int, int],
    override: str | Path | Image.Image | None = None,
    transparent: bool = False,
) -> Image.Image | None:
    """Return the RGBA background at ``size`` or ``None`` for a transparent canvas."""
    if isinstance(override, Image.Image):
        return cover_fit(override, size)
    source = background_source(project, override, transparent=transparent)
    if source is None:
        if project.background_color:
            return Image.new("RGBA", size, (*parse_color(project.background_color), 255))
        return None
    text = str(source)
    if text in ("transparent", "none"):
        return None
    if text.startswith("color:"):
        return Image.new("RGBA", size, (*parse_color(text[6:]), 255))
    key = text[len("sample:") :] if text.startswith("sample:") else text
    if key in list_samples():
        return _sample_cached(key, size[0], size[1]).copy()
    path = Path(text)
    if not path.is_file():
        raise ProjectError(f"Background not found: {text}")
    with Image.open(path) as im:
        reference = ImageOps.exif_transpose(im)
        fitted = cover_fit(reference, size)
        fitted.info.clear()
        return fitted


def _convert_units(project: Project, callouts: list[Callout], w: int, h: int) -> list[Callout]:
    pixels = uses_pixels(project)
    sx = w / project.width if pixels else w
    sy = h / project.height if pixels else h
    sr = min(sx, sy) if pixels else min(w, h)
    out: list[Callout] = []
    for c in callouts:
        data = dict(c.data)
        for key in ("anchor", "label", "target", "loupe", "from", "to"):
            if key in data:
                px, py = data[key]
                data[key] = (px * sx, py * sy)
        if "rect" in data:
            rx, ry, rw, rh = data["rect"]
            data["rect"] = (rx * sx, ry * sy, rw * sx, rh * sy)
        for key in ("radius", "loupe_radius"):
            if key in data:
                data[key] = data[key] * sr
        out.append(
            Callout(
                type=c.type,
                data=data,
                start=c.start,
                end=c.end,
                intro=c.intro,
                outro=c.outro,
                theme=c.theme,
                accent=c.accent,
                id=c.id,
            )
        )
    return out


def render_overlay(
    project: Project,
    t: float,
    size: tuple[int, int] | None = None,
    background: Image.Image | None = None,
    supersample: int = 2,
    theme: str | None = None,
    *,
    bake_effects: bool = False,
) -> tuple[Image.Image, Image.Image]:
    """Render callouts at time ``t``.

    Returns ``(base, overlay)`` at output resolution ``size``: ``base`` is the background with
    destructive effects (pixelation, blur, spotlight dimming) applied, ``overlay`` is the
    transparent annotation layer. With bake_effects, the latter also includes active
    blur and pixelation patches underneath the annotations.
    """
    if not math.isfinite(t) or t < 0:
        raise ProjectError("Frame time must be finite and nonnegative")
    out_w, out_h = size or (project.width, project.height)
    ss = max(1, int(supersample))
    w, h = out_w * ss, out_h * ss
    if background is None:
        base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        source = base
    else:
        base = background.convert("RGBA")
        if base.size != (w, h):
            base = base.resize((w, h), Image.Resampling.LANCZOS)
        source = base.copy()
    overlay = new_layer((w, h))
    effects = None
    project_theme = get_theme(theme or project.theme)
    callouts = _convert_units(project, project.callouts, w, h)
    ctx = Ctx(width=w, height=h, ss=ss, source=source, theme=project_theme, time=t)

    for callout in callouts:
        tm = timing_for(callout, t, project.duration)
        if not tm.visible:
            continue
        ctx.theme = theme_with_accent(get_theme(callout.theme or project_theme.name), callout.accent)
        if callout.type == "redact":
            if bake_effects and effects is None and callout.get("mode") in ("blur", "pixelate"):
                effects = new_layer((w, h))
            render_redact(
                base, overlay, ctx, callout, tm, effects=effects, has_background=background is not None
            )
        elif callout.type == "box":
            # spotlight dimming must darken the base, so render box into a temp layer over base
            RENDERERS["box"](overlay, ctx, callout, tm)
        else:
            RENDERERS[callout.type](overlay, ctx, callout, tm)

    if ss != 1:
        base = base.resize((out_w, out_h), Image.Resampling.LANCZOS)
        overlay = overlay.resize((out_w, out_h), Image.Resampling.LANCZOS)
    if effects is not None:
        if ss != 1:
            # Average subpixel coverage without extending a filter beyond its footprint.
            effects = effects.resize((out_w, out_h), Image.Resampling.BOX)
        effects.alpha_composite(overlay)
        overlay = effects
    return base, overlay


def _compose_frame(
    project: Project,
    t: float,
    size: tuple[int, int],
    bg: Image.Image | None,
    transparent: bool,
    supersample: int,
    theme: str | None,
) -> Image.Image:
    """Compose an already resolved background for previews, stills and animations."""
    base, overlay = render_overlay(project, t, size, bg, supersample, theme, bake_effects=transparent)
    if transparent or bg is None:
        # PNG stores RGB even at zero opacity. Omit invisible source colors.
        clear = overlay.getchannel("A").point([255] + [0] * 255)
        overlay.paste((0, 0, 0, 0), mask=clear)
        return overlay
    base.alpha_composite(overlay)
    return base


def render_frame(
    project: Project,
    t: float,
    size: tuple[int, int] | None = None,
    background: str | Path | Image.Image | None = None,
    transparent: bool = False,
    supersample: int = 2,
    theme: str | None = None,
) -> Image.Image:
    out_size = size or (project.width, project.height)
    bg = resolve_background(project, out_size, background, transparent=transparent)
    return _compose_frame(project, t, out_size, bg, transparent, supersample, theme)


def iter_frame_times(project: Project, fps: int | None = None) -> list[float]:
    rate = fps or project.fps
    count = max(1, int(round(project.duration * rate)))
    return [i / rate for i in range(count)]
