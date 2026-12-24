"""Low-level drawing helpers shared by callout primitives (supersampled RGBA canvas)."""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from callouts.color import RGB, with_alpha
from callouts.fonts import text_width
from callouts.geometry import Point, polyline_prefix


def new_layer(size: tuple[int, int]) -> Image.Image:
    return Image.new("RGBA", size, (0, 0, 0, 0))


def draw_polyline(
    draw: ImageDraw.ImageDraw,
    points: list[Point],
    color: tuple[int, ...],
    width: float,
) -> None:
    if len(points) < 2:
        return
    w = max(1, int(round(width)))
    draw.line([(float(x), float(y)) for x, y in points], fill=color, width=w, joint="curve")
    # Round caps.
    r = w / 2.0
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def stroke_progress(
    draw: ImageDraw.ImageDraw,
    points: list[Point],
    progress: float,
    color: tuple[int, ...],
    width: float,
    halo: tuple[int, ...] | None = None,
    halo_extra: float = 0.0,
) -> None:
    pts = polyline_prefix(points, progress)
    if halo is not None and halo_extra > 0:
        draw_polyline(draw, pts, halo, width + halo_extra)
    draw_polyline(draw, pts, color, width)


def circle(
    draw: ImageDraw.ImageDraw,
    center: Point,
    radius: float,
    fill: tuple[int, ...] | None = None,
    outline: tuple[int, ...] | None = None,
    width: float = 1.0,
) -> None:
    cx, cy = center
    draw.ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        fill=fill,
        outline=outline,
        width=max(1, int(round(width))),
    )


def arc(
    draw: ImageDraw.ImageDraw,
    center: Point,
    radius: float,
    start: float,
    end: float,
    color: tuple[int, ...],
    width: float,
) -> None:
    cx, cy = center
    draw.arc(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        start=start,
        end=end,
        fill=color,
        width=max(1, int(round(width))),
    )


def dashed_circle(
    draw: ImageDraw.ImageDraw,
    center: Point,
    radius: float,
    color: tuple[int, ...],
    width: float,
    dashes: int = 24,
    duty: float = 0.55,
    rotation: float = 0.0,
    progress: float = 1.0,
) -> None:
    if progress <= 0:
        return
    step = 360.0 / dashes
    visible = int(math.ceil(dashes * progress))
    for i in range(visible):
        a0 = rotation + i * step
        a1 = a0 + step * duty
        if i == visible - 1:
            frac = dashes * progress - i
            a1 = a0 + step * duty * min(1.0, frac)
        arc(draw, center, radius, a0, a1, color, width)


def draw_text_tracked(
    draw: ImageDraw.ImageDraw,
    xy: Point,
    text: str,
    font,
    fill: tuple[int, ...],
    tracking: float = 0.0,
    anchor_y: str = "a",
) -> None:
    """Draw text with letter spacing; ``xy`` is the left baseline-ascent origin."""
    x, y = xy
    if not tracking:
        draw.text((x, y), text, font=font, fill=fill, anchor="l" + anchor_y)
        return
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill, anchor="l" + anchor_y)
        x += float(font.getlength(ch)) + tracking


def measure(font, text: str, tracking: float = 0.0) -> float:
    return text_width(font, text, tracking)


def shadow_for(
    layer: Image.Image,
    blur: float,
    offset: tuple[float, float],
    opacity: float,
    color: RGB = (0, 0, 0),
) -> Image.Image:
    """Build a drop shadow from a layer's alpha channel."""
    alpha = layer.getchannel("A")
    if opacity <= 0:
        return new_layer(layer.size)
    shadow_alpha = alpha.point(lambda v: int(v * opacity))
    shadow = Image.new("RGBA", layer.size, with_alpha(color, 1.0))
    shadow.putalpha(shadow_alpha)
    if blur > 0:
        # Blur only the bounding box of the shape (plus padding) instead of the whole frame.
        bbox = alpha.getbbox()
        if bbox is None:
            return new_layer(layer.size)
        pad = int(blur * 3) + 2
        cx0, cy0 = max(0, bbox[0] - pad), max(0, bbox[1] - pad)
        cx1, cy1 = min(layer.size[0], bbox[2] + pad), min(layer.size[1], bbox[3] + pad)
        crop = shadow.crop((cx0, cy0, cx1, cy1)).filter(ImageFilter.GaussianBlur(blur))
        shadow = new_layer(layer.size)
        shadow.paste(crop, (cx0, cy0))
    shifted = new_layer(layer.size)
    shifted.paste(shadow, (int(round(offset[0])), int(round(offset[1]))))
    return shifted


def composite_with_shadow(
    base: Image.Image,
    layer: Image.Image,
    blur: float,
    offset: tuple[float, float],
    opacity: float,
) -> None:
    if opacity > 0:
        base.alpha_composite(shadow_for(layer, blur, offset, opacity))
    base.alpha_composite(layer)


def scale_alpha(layer: Image.Image, factor: float) -> Image.Image:
    if factor >= 0.999:
        return layer
    factor = max(0.0, factor)
    alpha = layer.getchannel("A").point(lambda v: int(v * factor))
    out = layer.copy()
    out.putalpha(alpha)
    return out


def shape_mask(
    size: tuple[int, int],
    shape: str,
    box: tuple[float, float, float, float],
    radius: float = 0.0,
) -> Image.Image:
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    if shape == "rect":
        if radius > 0:
            d.rounded_rectangle(box, radius=radius, fill=255)
        else:
            d.rectangle(box, fill=255)
    else:
        d.ellipse(box, fill=255)
    return mask


def multiply_masks(a: Image.Image, b: Image.Image) -> Image.Image:
    return ImageChops.multiply(a, b)
