"""The six callout primitives and the shared label-card renderer."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from callouts.color import mix, with_alpha
from callouts.draw import (
    arc,
    circle,
    composite_with_shadow,
    dashed_circle,
    draw_polyline,
    draw_text_tracked,
    measure,
    new_layer,
    scale_alpha,
    shape_mask,
    stroke_progress,
)
from callouts.easing import (
    clamp,
    ease_in_cubic,
    ease_in_out_cubic,
    ease_out_back,
    ease_out_cubic,
    span,
)
from callouts.fonts import load_font
from callouts.geometry import (
    Point,
    curved_arrow_points,
    distance,
    external_tangents,
    polyline_length,
    polyline_prefix,
    rounded_corner_polyline,
)
from callouts.project import Callout, ProjectError
from callouts.themes import Theme


@dataclass
class Ctx:
    """Rendering context in supersampled pixels."""

    width: int
    height: int
    ss: int
    source: Image.Image  # RGBA background at supersampled resolution
    theme: Theme
    time: float
    occupied: list[tuple[float, float, float, float]] = field(default_factory=list)

    @property
    def unit(self) -> float:
        """Scale relative to a 1080p frame, including supersampling."""
        return self.height / 1080.0

    @property
    def stroke(self) -> float:
        return self.theme.stroke * self.unit


@dataclass
class Timing:
    local: float
    intro: float
    fade: float
    visible: bool


def timing_for(callout: Callout, t: float, duration: float) -> Timing:
    end = callout.end if callout.end is not None else duration
    local = t - callout.start
    if local < 0 or t > end:
        return Timing(local, 0.0, 0.0, False)
    intro_len = callout.intro if callout.intro > 0 else 1e-6
    intro = clamp(local / intro_len) if callout.intro > 0 else 1.0
    fade = 1.0
    if callout.outro > 0 and callout.end is not None:
        fade = clamp((end - t) / callout.outro)
    return Timing(local, intro, fade, True)


# --------------------------------------------------------------------------- label card


@dataclass
class CardLayout:
    rect: tuple[float, float, float, float]
    title: str
    detail: str
    title_font: Any
    detail_font: Any
    title_size: float
    detail_size: float
    pad_x: float
    pad_y: float
    tracking: float
    attach: str = "right"


def layout_card(
    ctx: Ctx, anchor_label: Point, title: str, detail: str, side: str = "auto", anchor: Point | None = None
) -> CardLayout:
    theme = ctx.theme
    u = ctx.unit
    title_size = (40 if theme.title_role != "serif-bold" else 50) * u
    if theme.title_role.startswith("mono"):
        title_size = 34 * u
    detail_size = (27 if not theme.detail_role.startswith("serif") else 32) * u
    if theme.detail_role.startswith("mono"):
        detail_size = 23 * u
    title_font = load_font(theme.title_role, int(title_size))
    detail_font = load_font(theme.detail_role, int(detail_size))
    if theme.title_caps:
        title = title.upper()
    tracking = theme.title_tracking * title_size
    tw = measure(title_font, title, tracking)
    dw = measure(detail_font, detail)
    pad_x = 26 * u
    pad_y = 18 * u
    bar = 10 * u if theme.card_bar else 0.0
    content_w = max(tw, dw)
    card_w = content_w + pad_x * 2 + bar
    gap = 8 * u if detail else 0.0
    card_h = pad_y * 2 + title_size * 1.05 + (detail_size * 1.15 + gap if detail else 0.0)

    lx, ly = anchor_label
    # ``anchor_label`` is where the leader meets the card; decide which side of it the card sits.
    if side == "auto":
        if anchor is not None:
            dx = lx - anchor[0]
            dy = ly - anchor[1]
            side = ("right" if dx >= 0 else "left") if abs(dx) >= abs(dy) * 0.6 else "bottom" if dy >= 0 else "top"
        else:
            side = "right"
    if side == "right":
        x0, y0 = lx, ly - card_h / 2
    elif side == "left":
        x0, y0 = lx - card_w, ly - card_h / 2
    elif side == "bottom":
        x0, y0 = lx - card_w / 2, ly
    else:
        x0, y0 = lx - card_w / 2, ly - card_h
    margin = 24 * u
    x0 = min(max(x0, margin), ctx.width - card_w - margin)
    y0 = min(max(y0, margin), ctx.height - card_h - margin)
    layout = CardLayout(
        rect=(x0, y0, x0 + card_w, y0 + card_h),
        title=title,
        detail=detail,
        title_font=title_font,
        detail_font=detail_font,
        title_size=title_size,
        detail_size=detail_size,
        pad_x=pad_x,
        pad_y=pad_y,
        tracking=tracking,
        attach=side,
    )
    return layout


def draw_card(
    layer: Image.Image,
    ctx: Ctx,
    card: CardLayout,
    reveal: float = 1.0,
    alpha: float = 1.0,
) -> None:
    """Draw a label card. ``reveal`` wipes the card open horizontally (0..1)."""
    if reveal <= 0 or alpha <= 0:
        return
    theme = ctx.theme
    u = ctx.unit
    x0, y0, x1, y1 = card.rect
    h = y1 - y0
    radius = theme.card_radius * h
    card_layer = new_layer(layer.size)
    d = ImageDraw.Draw(card_layer)
    if radius > 1:
        d.rounded_rectangle(card.rect, radius=radius, fill=with_alpha(theme.card_fill, theme.card_alpha))
    else:
        d.rectangle(card.rect, fill=with_alpha(theme.card_fill, theme.card_alpha))
    if theme.card_border is not None:
        bw = max(1.0, (1.6 if theme.name != "minimal-white" else 1.4) * u)
        if theme.name == "minimal-white":
            bw = max(1.0, 1.5 * u)
        if radius > 1:
            d.rounded_rectangle(
                card.rect, radius=radius, outline=with_alpha(theme.card_border, 0.9), width=int(round(bw))
            )
        else:
            d.rectangle(card.rect, outline=with_alpha(theme.card_border, 0.9), width=int(round(bw)))
    bar_w = 0.0
    if theme.card_bar:
        bar_w = 10 * u
        inset = 0
        d.rectangle((x0 + inset, y0, x0 + bar_w, y1), fill=with_alpha(theme.accent, 1.0))
    if theme.hud_corners:
        c = 16 * u
        cw = max(2.0, 3.2 * u)
        col = with_alpha(theme.accent_alt, 1.0)
        off = 5 * u
        for cx, cy, sx, sy in (
            (x0 - off, y0 - off, 1, 1),
            (x1 + off, y0 - off, -1, 1),
            (x0 - off, y1 + off, 1, -1),
            (x1 + off, y1 + off, -1, -1),
        ):
            d.line((cx, cy, cx + sx * c, cy), fill=col, width=int(round(cw)))
            d.line((cx, cy, cx, cy + sy * c), fill=col, width=int(round(cw)))

    # Text
    tx = x0 + card.pad_x + bar_w
    title_top = y0 + card.pad_y
    draw_text_tracked(
        d,
        (tx, title_top + card.title_size * 0.52),
        card.title,
        card.title_font,
        with_alpha(theme.card_text, 1.0),
        card.tracking,
        anchor_y="m",
    )
    if card.detail:
        dy = title_top + card.title_size * 1.05 + 8 * u + card.detail_size * 0.55
        d.text(
            (tx, dy),
            card.detail,
            font=card.detail_font,
            fill=with_alpha(theme.card_detail, 1.0),
            anchor="lm",
        )

    if reveal < 1.0:
        mask = Image.new("L", layer.size, 0)
        md = ImageDraw.Draw(mask)
        pad = 30 * u
        e = ease_out_cubic(reveal)
        attach = card.attach
        if attach == "left":
            # card sits left of its anchor: wipe from the right edge leftwards
            md.rectangle((x1 + pad - (x1 - x0 + 2 * pad) * e, 0, layer.size[0], layer.size[1]), fill=255)
        elif attach == "bottom":
            md.rectangle((0, y0 - pad, layer.size[0], y0 - pad + (y1 - y0 + 2 * pad) * e), fill=255)
        elif attach == "top":
            md.rectangle((0, y1 + pad - (y1 - y0 + 2 * pad) * e, layer.size[0], layer.size[1]), fill=255)
        else:
            md.rectangle((0, 0, x0 - pad + (x1 - x0 + 2 * pad) * e, layer.size[1]), fill=255)
        card_layer.putalpha(
            Image.fromarray(np.minimum(np.asarray(card_layer.getchannel("A")), np.asarray(mask)).astype(np.uint8))
        )
    card_layer = scale_alpha(card_layer, alpha)
    composite_with_shadow(
        layer,
        card_layer,
        blur=14 * u,
        offset=(0, 6 * u),
        opacity=theme.card_shadow * alpha * min(1.0, reveal * 1.5),
    )


def card_edge_point(rect: tuple[float, float, float, float], toward: Point, gap: float = 0.0) -> tuple[Point, str]:
    """Point on the card boundary where a leader coming from ``toward`` should land.

    Prefers the left/right edges when the anchor lies horizontally outside the card, which
    gives the classic horizontal shoulder into the label.
    """
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    tx, ty = toward
    if tx >= x1:
        return (x1 + gap, min(max(ty, y0), y1) if y0 <= ty <= y1 else cy), "right"
    if tx <= x0:
        return (x0 - gap, min(max(ty, y0), y1) if y0 <= ty <= y1 else cy), "left"
    if ty <= y0:
        return (cx, y0 - gap), "top"
    if ty >= y1:
        return (cx, y1 + gap), "bottom"
    # Anchor inside the card: fall back to the nearest side.
    dists = {"left": tx - x0, "right": x1 - tx, "top": ty - y0, "bottom": y1 - ty}
    side = min(dists, key=dists.get)
    return {
        "left": ((x0, cy), "left"),
        "right": ((x1, cy), "right"),
        "top": ((cx, y0), "top"),
        "bottom": ((cx, y1), "bottom"),
    }[side]


def anchor_dot(d: ImageDraw.ImageDraw, ctx: Ctx, p: Point, scale: float, alpha: float = 1.0) -> None:
    if scale <= 0 or alpha <= 0:
        return
    theme = ctx.theme
    u = ctx.unit
    r = 8.0 * u * scale
    ring = 3.2 * u * scale
    if theme.name == "forensic-hud":
        circle(d, p, r * 1.25, outline=with_alpha(theme.dot_ring, alpha), width=ring * 0.8)
        circle(d, p, r * 0.35, fill=with_alpha(theme.accent, alpha))
        return
    if theme.name == "minimal-white":
        circle(d, p, r * 0.75, fill=with_alpha(theme.dot_fill, alpha))
        circle(d, p, r * 1.45, outline=with_alpha(theme.dot_ring, 0.8 * alpha), width=ring * 0.55)
        return
    circle(d, p, r + ring, fill=with_alpha(theme.dot_ring, alpha))
    circle(d, p, r, fill=with_alpha(theme.dot_fill, alpha))


def _halo(ctx: Ctx) -> tuple[tuple[int, ...] | None, float]:
    theme = ctx.theme
    if theme.line_halo is None:
        return None, 0.0
    return with_alpha(theme.line_halo, theme.halo_alpha), 4.0 * ctx.unit


# --------------------------------------------------------------------------- leader


def leader_geometry(ctx: Ctx, callout: Callout) -> tuple[Point, CardLayout, list[Point], str]:
    anchor: Point = callout.get("anchor")
    label = callout.get("label")
    title = callout.get("title", "") or ""
    detail = callout.get("detail", "") or ""
    side = callout.get("side", "auto")
    if label is None:
        label = (min(0.95, anchor[0] + 0.18), max(0.05, anchor[1] - 0.18))
    card = layout_card(ctx, label, title, detail, side, anchor)
    edge, edge_side = card_edge_point(card.rect, anchor)
    style = callout.get("style", "elbow")
    u = ctx.unit
    if style == "straight":
        pts = [anchor, edge]
    else:
        # Route anchor -> knee -> edge so the final segment enters the card perpendicular
        # to its edge, with a short straight shoulder before the card.
        shoulder = 26 * u
        if edge_side in ("left", "right"):
            sign = -1.0 if edge_side == "left" else 1.0
            outside = (anchor[0] - edge[0]) * sign > 0
            if abs(anchor[1] - edge[1]) < 2 * u:
                pts = [anchor, edge]
            elif outside and abs(anchor[0] - edge[0]) > shoulder * 2.2:
                # vertical drop at the anchor, then horizontal shoulder into the card
                pts = [anchor, (anchor[0], edge[1]), edge]
            elif outside:
                sx = edge[0] + sign * shoulder
                pts = [anchor, (sx, anchor[1]), (sx, edge[1]), edge]
            else:
                pts = [anchor, (anchor[0], edge[1]), edge]
        else:
            sign = -1.0 if edge_side == "top" else 1.0
            outside = (anchor[1] - edge[1]) * sign > 0
            if abs(anchor[0] - edge[0]) < 2 * u:
                pts = [anchor, edge]
            elif outside and abs(anchor[1] - edge[1]) > shoulder * 2.2:
                pts = [anchor, (edge[0], anchor[1]), edge]
            elif outside:
                sy = edge[1] + sign * shoulder
                pts = [anchor, (anchor[0], sy), (edge[0], sy), edge]
            else:
                pts = [anchor, (edge[0], anchor[1]), edge]
        pts = rounded_corner_polyline(pts, 14 * u)
    return anchor, card, pts, edge_side


def render_leader(layer: Image.Image, ctx: Ctx, callout: Callout, tm: Timing) -> None:
    anchor, card, pts, _ = leader_geometry(ctx, callout)
    ctx.occupied.append(card.rect)
    intro = tm.intro
    dot_p = ease_out_back(span(intro, 0.0, 0.22))
    line_p = ease_in_out_cubic(span(intro, 0.15, 0.68))
    card_p = span(intro, 0.55, 1.0)
    d = ImageDraw.Draw(layer)
    halo, halo_extra = _halo(ctx)
    if line_p > 0:
        stroke_progress(
            d,
            pts,
            line_p,
            with_alpha(ctx.theme.line, tm.fade),
            ctx.stroke,
            None if halo is None else (*halo[:3], int(halo[3] * tm.fade)),
            halo_extra,
        )
    if callout.get("dot", True):
        anchor_dot(d, ctx, anchor, dot_p, tm.fade)
    draw_card(layer, ctx, card, reveal=card_p, alpha=tm.fade)


# --------------------------------------------------------------------------- loupe


def loupe_geometry(ctx: Ctx, callout: Callout) -> tuple[Point, float, Point, float, float]:
    target: Point = callout.get("target")
    radius = float(callout.get("radius", 0.07))
    zoom = float(callout.get("zoom", 2.4))
    loupe_r = float(callout.get("loupe_radius", radius * zoom))
    loupe = callout.get("loupe")
    if loupe is None:
        # Place opposite the nearest corner, diagonally away from target.
        dx = -1.0 if target[0] > ctx.width / 2 else 1.0
        dy = -1.0 if target[1] > ctx.height / 2 else 1.0
        loupe = (
            target[0] + dx * (radius + loupe_r) * 1.25,
            target[1] + dy * (radius + loupe_r) * 1.05,
        )
        m = loupe_r + 30 * ctx.unit
        loupe = (min(max(loupe[0], m), ctx.width - m), min(max(loupe[1], m), ctx.height - m))
    return target, radius, loupe, loupe_r, zoom


def render_loupe(layer: Image.Image, ctx: Ctx, callout: Callout, tm: Timing) -> None:
    theme = ctx.theme
    u = ctx.unit
    target, radius, loupe, loupe_r, zoom = loupe_geometry(ctx, callout)
    shape = callout.get("shape", "circle")
    connectors = callout.get("connectors", True)
    intro = tm.intro

    src_p = ease_out_cubic(span(intro, 0.0, 0.3))
    conn_p = ease_in_out_cubic(span(intro, 0.22, 0.6))
    open_p = ease_out_back(span(intro, 0.4, 1.0), 1.1)

    # Magnified content
    if open_p > 0.01:
        scale = max(0.05, open_p)
        if shape == "rect":
            crop_box = (
                target[0] - radius * 1.25,
                target[1] - radius * 0.85,
                target[0] + radius * 1.25,
                target[1] + radius * 0.85,
            )
            out_hw, out_hh = loupe_r * 1.25, loupe_r * 0.85
        else:
            crop_box = (
                target[0] - radius,
                target[1] - radius,
                target[0] + radius,
                target[1] + radius,
            )
            out_hw = out_hh = loupe_r
        cx0, cy0, cx1, cy1 = crop_box
        cw, ch = max(1, int(round(cx1 - cx0))), max(1, int(round(cy1 - cy0)))
        crop = Image.new("RGBA", (cw, ch), (0, 0, 0, 255))
        sx0, sy0 = int(math.floor(cx0)), int(math.floor(cy0))
        region = ctx.source.crop((sx0, sy0, sx0 + cw, sy0 + ch))
        crop.paste(region, (0, 0))
        ow, oh = max(1, int(round(out_hw * 2 * scale))), max(1, int(round(out_hh * 2 * scale)))
        magnified = crop.resize((ow, oh), Image.Resampling.LANCZOS)
        mask = shape_mask((ow, oh), shape, (0, 0, ow - 1, oh - 1), radius=min(ow, oh) * 0.06)
        glass = new_layer((ow, oh))
        gd = ImageDraw.Draw(glass)
        gd.ellipse((ow * 0.08, oh * 0.05, ow * 0.55, oh * 0.32), fill=(255, 255, 255, 34))
        glass = glass.filter(ImageFilter.GaussianBlur(max(2.0, ow * 0.04)))
        magnified.alpha_composite(glass)
        magnified.putalpha(mask)
        a = tm.fade * clamp(open_p * 1.4)
        magnified = scale_alpha(magnified, a)
        px, py = int(round(loupe[0] - ow / 2)), int(round(loupe[1] - oh / 2))
        holder = new_layer(layer.size)
        holder.paste(magnified, (px, py))
        composite_with_shadow(layer, holder, blur=22 * u, offset=(0, 10 * u), opacity=0.55 * tm.fade)

        d = ImageDraw.Draw(layer)
        bw = max(2.0, ctx.stroke * 1.6)
        box = (loupe[0] - ow / 2, loupe[1] - oh / 2, loupe[0] + ow / 2, loupe[1] + oh / 2)
        corner_r = min(ow, oh) * 0.06
        if theme.loupe_ring_outer is not None:
            gap = 3.0 * u
            ob = (box[0] - bw / 2 - gap, box[1] - bw / 2 - gap, box[2] + bw / 2 + gap, box[3] + bw / 2 + gap)
            ow_ = max(1.5, 2.2 * u)
            if shape == "rect":
                d.rounded_rectangle(
                    ob, radius=corner_r + gap, outline=with_alpha(theme.loupe_ring_outer, a), width=int(round(ow_))
                )
            else:
                d.ellipse(ob, outline=with_alpha(theme.loupe_ring_outer, a), width=int(round(ow_)))
        if shape == "rect":
            d.rounded_rectangle(box, radius=corner_r, outline=with_alpha(theme.loupe_border, a), width=int(round(bw)))
        else:
            d.ellipse(box, outline=with_alpha(theme.loupe_border, a), width=int(round(bw)))
        if theme.hud_corners and shape == "circle":
            rr = ow / 2 + bw * 2.2
            for k in range(4):
                a0 = 45 + 90 * k - 12
                arc(d, loupe, rr, a0, a0 + 24, with_alpha(theme.accent_alt, a), bw * 0.8)
        caption = callout.get("caption")
        if caption:
            role = theme.detail_role
            f = load_font(role, int((25 if not role.startswith("serif") else 31) * u))
            text = caption.upper() if theme.title_caps else caption
            tw = measure(f, text)
            pad = 12 * u
            chip_h = 38 * u
            below = box[3] + 12 * u
            top = box[1] - 12 * u - chip_h if below + chip_h > ctx.height - 10 * u else below
            chip = (loupe[0] - tw / 2 - pad, top, loupe[0] + tw / 2 + pad, top + chip_h)
            chip_layer = new_layer(layer.size)
            cd = ImageDraw.Draw(chip_layer)
            rad = 4 * u if theme.card_radius < 0.05 else 8 * u
            cd.rounded_rectangle(chip, radius=rad, fill=with_alpha(theme.card_fill, theme.card_alpha))
            if theme.card_border is not None:
                cd.rounded_rectangle(
                    chip, radius=rad, outline=with_alpha(theme.card_border, 0.85), width=max(1, int(1.4 * u))
                )
            cd.text((loupe[0], top + chip_h / 2), text, font=f, fill=with_alpha(theme.card_text, 1.0), anchor="mm")
            layer.alpha_composite(scale_alpha(chip_layer, a * span(intro, 0.75, 1.0)))

    d = ImageDraw.Draw(layer)
    # source marker
    if src_p > 0:
        sw = max(1.5, ctx.stroke * 0.8)
        a = tm.fade
        if shape == "rect":
            hw, hh = radius * 1.25, radius * 0.85
            sbox = (target[0] - hw, target[1] - hh, target[0] + hw, target[1] + hh)
            perim = [
                (sbox[0], sbox[1]),
                (sbox[2], sbox[1]),
                (sbox[2], sbox[3]),
                (sbox[0], sbox[3]),
                (sbox[0], sbox[1]),
            ]
            stroke_progress(d, perim, src_p, with_alpha(theme.loupe_border, a), sw)
        else:
            arc(d, target, radius, -90, -90 + 360 * src_p, with_alpha(theme.loupe_border, a), sw)
        circle(d, target, 3.5 * u * src_p, fill=with_alpha(theme.loupe_border, a))

    # connectors
    if connectors and conn_p > 0 and shape == "circle":
        tans = external_tangents(target, radius, loupe, loupe_r)
        halo, halo_extra = _halo(ctx)
        for p1, p2 in tans:
            stroke_progress(
                d,
                [p1, p2],
                conn_p,
                with_alpha(theme.loupe_border, 0.95 * tm.fade),
                max(1.5, ctx.stroke * 0.7),
                None if halo is None else (*halo[:3], int(halo[3] * tm.fade)),
                halo_extra * 0.7,
            )
    elif connectors and conn_p > 0 and shape == "rect":
        hw, hh = radius * 1.25, radius * 0.85
        lhw, lhh = loupe_r * 1.25, loupe_r * 0.85
        halo, halo_extra = _halo(ctx)
        halo_c = None if halo is None else (*halo[:3], int(halo[3] * tm.fade))
        if abs(loupe[1] - target[1]) >= abs(loupe[0] - target[0]):
            sgn = 1.0 if loupe[1] > target[1] else -1.0
            pairs = [
                ((target[0] - hw, target[1] + sgn * hh), (loupe[0] - lhw, loupe[1] - sgn * lhh)),
                ((target[0] + hw, target[1] + sgn * hh), (loupe[0] + lhw, loupe[1] - sgn * lhh)),
            ]
        else:
            sgn = 1.0 if loupe[0] > target[0] else -1.0
            pairs = [
                ((target[0] + sgn * hw, target[1] - hh), (loupe[0] - sgn * lhw, loupe[1] - lhh)),
                ((target[0] + sgn * hw, target[1] + hh), (loupe[0] - sgn * lhw, loupe[1] + lhh)),
            ]
        for p1, p2 in pairs:
            stroke_progress(
                d,
                [p1, p2],
                conn_p,
                with_alpha(theme.loupe_border, 0.95 * tm.fade),
                max(1.5, ctx.stroke * 0.7),
                halo_c,
                halo_extra * 0.7,
            )


# --------------------------------------------------------------------------- ring


def render_ring(layer: Image.Image, ctx: Ctx, callout: Callout, tm: Timing) -> None:
    theme = ctx.theme
    u = ctx.unit
    target: Point = callout.get("target")
    radius = float(callout.get("radius", 0.09))
    style = callout.get("style", "pulse")
    rings = int(callout.get("rings", 3))
    period = float(callout.get("period", 1.8))
    intro = tm.intro
    appear = ease_out_back(span(intro, 0.0, 0.45), 1.2)
    fade = tm.fade
    d = ImageDraw.Draw(layer)
    col = theme.accent if theme.name != "museum-ink" else theme.accent
    base_w = max(2.0, ctx.stroke * 1.1)
    if appear <= 0:
        return
    r = radius * appear

    # expanding pulse waves
    t_after = max(0.0, tm.local - callout.intro * 0.3)
    wave_alpha = span(intro, 0.3, 0.8)
    for i in range(rings):
        phase = ((t_after / period) + i / rings) % 1.0
        rr = r * (1.0 + 0.75 * ease_out_cubic(phase))
        a = (1.0 - phase) ** 1.4 * 0.85 * wave_alpha * fade
        if a <= 0.01:
            continue
        w = base_w * (1.0 - 0.45 * phase)
        circle(d, target, rr, outline=with_alpha(col, a), width=w)

    # main ring
    sweep = ease_out_cubic(span(intro, 0.0, 0.5))
    if style == "reticle":
        arc(d, target, r, -90, -90 + 360 * sweep, with_alpha(col, fade), base_w)
        # rotating dashed outer ring
        rot = (tm.local * 40.0) % 360.0
        dashed_circle(
            d,
            target,
            r * 1.22,
            with_alpha(col, 0.9 * fade),
            base_w * 0.7,
            dashes=36,
            duty=0.45,
            rotation=rot,
            progress=span(intro, 0.3, 0.9),
        )
        # crosshair ticks
        tick_p = ease_out_cubic(span(intro, 0.35, 0.85))
        if tick_p > 0:
            gap = r * 0.35
            inner = r * 1.22 + 8 * u
            outer = inner + r * 0.32 * tick_p
            for ang in (0, 90, 180, 270):
                a = math.radians(ang)
                p0 = (target[0] + (inner - gap * 0 + 0) * math.cos(a), target[1] + (inner) * math.sin(a))
                p1 = (target[0] + outer * math.cos(a), target[1] + outer * math.sin(a))
                draw_polyline(
                    d, [p0, p1], with_alpha(theme.accent_alt if theme.name == "forensic-hud" else col, fade), base_w
                )
        # corner brackets
        br = span(intro, 0.45, 1.0)
        if br > 0:
            half = r * 1.55
            L = half * 0.32 * ease_out_cubic(br)
            bw = base_w * 0.9
            for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                x = target[0] + sx * half
                y = target[1] + sy * half
                draw_polyline(d, [(x - sx * L, y), (x, y), (x, y - sy * L)], with_alpha(col, fade), bw)
    else:
        arc(d, target, r, -90, -90 + 360 * sweep, with_alpha(col, fade), base_w * 1.15)
        circle(d, target, r * 0.62, outline=with_alpha(col, 0.55 * fade * sweep), width=base_w * 0.6)
    # centre dot
    dot_p = ease_out_back(span(intro, 0.1, 0.4))
    if dot_p > 0:
        circle(d, target, 6.5 * u * dot_p, fill=with_alpha(col, fade))


# --------------------------------------------------------------------------- box


def render_box(layer: Image.Image, ctx: Ctx, callout: Callout, tm: Timing) -> None:
    theme = ctx.theme
    u = ctx.unit
    x, y, w, h = callout.get("rect")
    style = callout.get("style", "brackets")
    dim = bool(callout.get("dim", False))
    intro = tm.intro
    fade = tm.fade
    x0, y0, x1, y1 = x, y, x + w, y + h
    ctx.occupied.append((x0, y0, x1, y1))

    if dim:
        dim_p = ease_in_out_cubic(span(intro, 0.0, 0.6)) * fade
        if dim_p > 0:
            overlay = Image.new("RGBA", layer.size, (0, 0, 0, int(255 * theme.spotlight * dim_p)))
            hole = Image.new("L", layer.size, 0)
            hd = ImageDraw.Draw(hole)
            hd.rounded_rectangle((x0, y0, x1, y1), radius=8 * u, fill=255)
            hb = 10 * u
            pad = int(hb * 3) + 2
            hx0, hy0 = max(0, int(x0) - pad), max(0, int(y0) - pad)
            hx1, hy1 = min(layer.size[0], int(x1) + pad), min(layer.size[1], int(y1) + pad)
            blurred = hole.crop((hx0, hy0, hx1, hy1)).filter(ImageFilter.GaussianBlur(hb))
            hole = Image.new("L", layer.size, 0)
            hole.paste(blurred, (hx0, hy0))
            a = overlay.getchannel("A")
            a = Image.fromarray((np.asarray(a).astype(np.float32) * (1 - np.asarray(hole) / 255.0)).astype(np.uint8))
            overlay.putalpha(a)
            layer.alpha_composite(overlay)

    d = ImageDraw.Draw(layer)
    col = with_alpha(theme.accent if theme.name != "museum-ink" else theme.line, fade)
    halo, halo_extra = _halo(ctx)
    halo_c = None if halo is None else (*halo[:3], int(halo[3] * fade))
    bw = max(2.0, ctx.stroke * 1.25)
    p = ease_in_out_cubic(span(intro, 0.1 if dim else 0.0, 0.85))
    if style == "brackets":
        L = min(w, h) * 0.26
        grow = ease_out_cubic(p)
        for cx, cy, sx, sy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            pts = [(cx + sx * L, cy), (cx, cy), (cx, cy + sy * L)]
            stroke_progress(d, pts, grow, col, bw, halo_c, halo_extra)
        if theme.hud_corners:
            tick = span(intro, 0.6, 1.0)
            if tick > 0:
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                tl = 14 * u * tick
                for a, b in (
                    ((mx, y0 - 6 * u), (mx, y0 - 6 * u - tl)),
                    ((mx, y1 + 6 * u), (mx, y1 + 6 * u + tl)),
                    ((x0 - 6 * u, my), (x0 - 6 * u - tl, my)),
                    ((x1 + 6 * u, my), (x1 + 6 * u + tl, my)),
                ):
                    draw_polyline(d, [a, b], with_alpha(theme.accent_alt, fade), bw * 0.7)
    else:
        perim = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        if style == "dashed":
            pts = polyline_prefix(perim, p)
            total = polyline_length(perim)
            dash = 22 * u
            gap = 14 * u
            drawn = polyline_length(pts) if len(pts) > 1 else 0
            pos = 0.0
            while pos < drawn:
                seg = polyline_slice_safe(perim, pos / total, min(drawn, pos + dash) / total)
                if halo_c is not None:
                    draw_polyline(d, seg, halo_c, bw + halo_extra)
                draw_polyline(d, seg, col, bw)
                pos += dash + gap
        else:
            stroke_progress(d, perim, p, col, bw, halo_c, halo_extra)

    title = callout.get("title")
    if title:
        lp = span(intro, 0.6, 1.0)
        if lp > 0:
            pos = callout.get("label_position", "top")
            f = load_font(theme.title_role, int((30 if not theme.title_role.startswith("serif") else 38) * u))
            text = title.upper() if theme.title_caps else title
            tracking = theme.title_tracking * 30 * u
            tw = measure(f, text, tracking)
            pad_x, pad_y = 16 * u, 9 * u
            th = (30 if not theme.title_role.startswith("serif") else 38) * u
            tag_h = th + pad_y * 2
            clear = 18 * u + (16 * u if theme.hud_corners else 0.0)
            if pos == "top" and y0 - clear - tag_h < 8 * u:
                pos = "bottom"
            if pos == "bottom" and y1 + clear + tag_h > ctx.height - 8 * u:
                pos = "top"
            top = y0 - clear - tag_h if pos == "top" else y1 + clear
            rect = (x0, top, x0 + tw + pad_x * 2, top + tag_h)
            if rect[2] > ctx.width - 8 * u:
                shift = rect[2] - (ctx.width - 8 * u)
                rect = (rect[0] - shift, rect[1], rect[2] - shift, rect[3])
            cy = (rect[1] + rect[3]) / 2
            tag = new_layer(layer.size)
            td = ImageDraw.Draw(tag)
            rad = theme.card_radius * (rect[3] - rect[1])
            fill = theme.accent if theme.name == "editorial-vox" else theme.card_fill
            txt_col = (17, 17, 19) if theme.name == "editorial-vox" else theme.card_text
            if rad > 1:
                td.rounded_rectangle(rect, radius=rad, fill=with_alpha(fill, 0.96))
            else:
                td.rectangle(rect, fill=with_alpha(fill, 0.96))
            if theme.card_border is not None and theme.name != "editorial-vox":
                if rad > 1:
                    td.rounded_rectangle(
                        rect, radius=rad, outline=with_alpha(theme.card_border, 0.9), width=max(1, int(1.5 * u))
                    )
                else:
                    td.rectangle(rect, outline=with_alpha(theme.card_border, 0.9), width=max(1, int(1.5 * u)))
            draw_text_tracked(td, (rect[0] + pad_x, cy), text, f, with_alpha(txt_col, 1.0), tracking, anchor_y="m")
            ctx.occupied.append(rect)
            tag = scale_alpha(tag, fade * ease_out_cubic(lp))
            composite_with_shadow(layer, tag, 10 * u, (0, 4 * u), theme.card_shadow)


def polyline_slice_safe(points: list[Point], a: float, b: float) -> list[Point]:
    from callouts.geometry import polyline_slice

    return polyline_slice(points, a, b)


# --------------------------------------------------------------------------- redact


def render_redact(
    base: Image.Image,
    layer: Image.Image,
    ctx: Ctx,
    callout: Callout,
    tm: Timing,
    *,
    effects: Image.Image | None = None,
    has_background: bool = True,
) -> None:
    """Redaction modifies the base image (pixelate/blur) and draws bars on the overlay."""
    theme = ctx.theme
    u = ctx.unit
    x, y, w, h = callout.get("rect")
    mode = callout.get("mode", "bar")
    reveal = bool(callout.get("reveal", False))
    strength = float(callout.get("strength", 1.0))
    intro = tm.intro
    fade = tm.fade
    x0, y0, x1, y1 = int(round(x)), int(round(y)), int(round(x + w)), int(round(y + h))
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(ctx.width, x1), min(ctx.height, y1)
    if x1 <= x0 or y1 <= y0:
        return
    p = ease_in_out_cubic(intro)
    # reveal: starts covered, retracts to reveal
    cover = 1.0 - p if reveal else p
    cover *= fade if callout.end is not None else 1.0
    if cover <= 0.001:
        return
    full_w = x1 - x0
    cur_x1 = x0 + int(round(full_w * cover))
    if cur_x1 <= x0:
        return

    if mode in ("pixelate", "blur"):
        if not has_background:
            raise ProjectError("Blur and pixelation need a background reference")
        region = base.crop((x0, y0, cur_x1, y1))
        rw, rh = region.size
        if mode == "pixelate":
            block = max(2, int(round(min(w, h) * 0.16 * strength)))
            small = region.resize((max(1, rw // block), max(1, rh // block)), Image.Resampling.BOX)
            processed = small.resize((rw, rh), Image.Resampling.NEAREST)
        else:
            # Premultiply so colors from transparent input pixels cannot enter the blur.
            radius = max(2.0, h * 0.22 * strength)
            processed = region.convert("RGBa").filter(ImageFilter.GaussianBlur(radius)).convert("RGBA")
        base.paste(processed, (x0, y0))
        if effects is not None:
            # Copy only the pixels actually filtered at this point in the animation.
            effects.paste(processed, (x0, y0))
        d = ImageDraw.Draw(layer)
        if theme.name in ("forensic-hud", "minimal-white"):
            d.rectangle((x0, y0, cur_x1, y1), outline=with_alpha(theme.accent, 0.8 * fade), width=max(1, int(2 * u)))
        return

    d = ImageDraw.Draw(layer)
    d.rectangle((x0, y0, cur_x1, y1), fill=with_alpha(theme.redact_fill, 1.0))
    if theme.name == "editorial-vox":
        d.rectangle((x0, y1 - max(2, int(4 * u)), cur_x1, y1), fill=with_alpha(theme.accent, 1.0))
    caption = callout.get("caption")
    if caption and cover > 0.98:
        f = load_font("mono-bold" if theme.name == "forensic-hud" else "sans-bold", int(h * 0.42))
        text = caption.upper()
        if measure(f, text) < full_w * 0.9:
            d.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=f, fill=with_alpha(theme.redact_text, 0.92), anchor="mm")


# --------------------------------------------------------------------------- arrow


def render_arrow(layer: Image.Image, ctx: Ctx, callout: Callout, tm: Timing) -> None:
    theme = ctx.theme
    u = ctx.unit
    start: Point = callout.get("from")
    end: Point = callout.get("to")
    curve = float(callout.get("curve", 0.22))
    head = callout.get("head", True)
    intro = tm.intro
    fade = tm.fade
    pts, ctrl = curved_arrow_points(start, end, curve)
    p = ease_in_out_cubic(span(intro, 0.05, 0.85))
    d = ImageDraw.Draw(layer)
    col = with_alpha(theme.accent if theme.name != "museum-ink" else theme.line, fade)
    halo, halo_extra = _halo(ctx)
    halo_c = None if halo is None else (*halo[:3], int(halo[3] * fade))
    bw = max(2.0, ctx.stroke * 1.6)
    head_len = 34 * u
    total = polyline_length(pts)

    # shorten shaft so it ends at the base of the arrowhead
    shaft_fraction = 1.0
    if head and total > 0:
        shaft_fraction = max(0.0, 1.0 - (head_len * 0.75) / total)
    if p > 0:
        stroke_progress(d, pts, min(p, shaft_fraction) if head else p, col, bw, halo_c, halo_extra)

    if callout.get("tail_dot", False):
        anchor_dot(d, ctx, start, ease_out_back(span(intro, 0.0, 0.2)), fade)

    if head:
        hp = span(intro, 0.78, 1.0)
        if hp > 0:
            s = ease_out_back(hp, 1.3)
            # tangent at end
            tx, ty = end[0] - ctrl[0], end[1] - ctrl[1]
            n = math.hypot(tx, ty) or 1.0
            tx, ty = tx / n, ty / n
            nx, ny = -ty, tx
            L = head_len * s
            Wd = head_len * 0.46 * s
            base = (end[0] - tx * L, end[1] - ty * L)
            tri = [end, (base[0] + nx * Wd, base[1] + ny * Wd), (base[0] - nx * Wd, base[1] - ny * Wd)]
            if halo_c is not None:
                cx = sum(q[0] for q in tri) / 3
                cy = sum(q[1] for q in tri) / 3
                grown = []
                for qx, qy in tri:
                    vx, vy = qx - cx, qy - cy
                    m = math.hypot(vx, vy) or 1
                    grown.append((qx + vx / m * halo_extra * 0.6, qy + vy / m * halo_extra * 0.6))
                d.polygon(grown, fill=halo_c)
            d.polygon(tri, fill=col)


RENDERERS = {
    "leader": render_leader,
    "loupe": render_loupe,
    "ring": render_ring,
    "box": render_box,
    "arrow": render_arrow,
}

__all__ = [
    "Ctx",
    "Timing",
    "timing_for",
    "render_redact",
    "RENDERERS",
    "leader_geometry",
    "loupe_geometry",
    "layout_card",
    "mix",
    "distance",
    "ease_in_cubic",
]
