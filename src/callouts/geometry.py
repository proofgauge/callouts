"""Geometry helpers: polylines, Bezier curves, partial strokes, circle tangents."""

from __future__ import annotations

import math

Point = tuple[float, float]


def distance(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def lerp_point(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def polyline_length(points: list[Point]) -> float:
    return sum(distance(points[i], points[i + 1]) for i in range(len(points) - 1))


def polyline_prefix(points: list[Point], fraction: float) -> list[Point]:
    """Return the leading portion of a polyline covering ``fraction`` of its length."""
    if len(points) < 2 or fraction <= 0.0:
        return points[:1]
    if fraction >= 1.0:
        return list(points)
    total = polyline_length(points)
    if total <= 0.0:
        return list(points)
    target = total * fraction
    out: list[Point] = [points[0]]
    walked = 0.0
    for i in range(len(points) - 1):
        seg = distance(points[i], points[i + 1])
        if walked + seg >= target:
            u = (target - walked) / seg if seg > 0 else 0.0
            out.append(lerp_point(points[i], points[i + 1], u))
            return out
        out.append(points[i + 1])
        walked += seg
    return out


def polyline_slice(points: list[Point], start: float, end: float) -> list[Point]:
    """Portion of a polyline between arc-length fractions ``start`` and ``end``."""
    if end <= start:
        return []
    tail = polyline_prefix(points, end)
    if start <= 0.0:
        return tail
    # Reverse trick: take prefix of reversed tail.
    tail_len = polyline_length(tail)
    total = polyline_length(points)
    if tail_len <= 0.0 or total <= 0.0:
        return tail
    keep = 1.0 - (start * total) / tail_len
    return list(reversed(polyline_prefix(list(reversed(tail)), max(0.0, keep))))


def quadratic_bezier(p0: Point, p1: Point, p2: Point, steps: int = 64) -> list[Point]:
    pts: list[Point] = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def quadratic_derivative(p0: Point, p1: Point, p2: Point, t: float) -> Point:
    dx = 2 * (1 - t) * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0])
    dy = 2 * (1 - t) * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1])
    return (dx, dy)


def curved_arrow_points(start: Point, end: Point, curve: float = 0.25, steps: int = 72) -> tuple[list[Point], Point]:
    """Quadratic curve from ``start`` to ``end`` bowed by ``curve`` (fraction of length).

    Positive ``curve`` bows to the left of the direction of travel (screen space: up when
    travelling right). Returns the sampled points and the control point.
    """
    mx, my = (start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy) or 1.0
    nx, ny = dy / length, -dx / length
    ctrl = (mx + nx * curve * length, my + ny * curve * length)
    return quadratic_bezier(start, ctrl, end, steps), ctrl


def rounded_corner_polyline(points: list[Point], radius: float, steps: int = 10) -> list[Point]:
    """Replace interior corners of a polyline with circular arcs."""
    if len(points) < 3 or radius <= 0:
        return list(points)
    out: list[Point] = [points[0]]
    for i in range(1, len(points) - 1):
        prev, corner, nxt = points[i - 1], points[i], points[i + 1]
        d1 = distance(prev, corner)
        d2 = distance(corner, nxt)
        r = min(radius, d1 / 2.0, d2 / 2.0)
        if r <= 0.5:
            out.append(corner)
            continue
        a = lerp_point(corner, prev, r / d1)
        b = lerp_point(corner, nxt, r / d2)
        out.append(a)
        for s in range(1, steps):
            t = s / steps
            # Quadratic approximation of the corner arc.
            u = 1 - t
            x = u * u * a[0] + 2 * u * t * corner[0] + t * t * b[0]
            y = u * u * a[1] + 2 * u * t * corner[1] + t * t * b[1]
            out.append((x, y))
        out.append(b)
    out.append(points[-1])
    return out


def external_tangents(c1: Point, r1: float, c2: Point, r2: float) -> list[tuple[Point, Point]]:
    """External tangent segments between two circles (empty if one contains the other)."""
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    if d <= abs(r2 - r1) + 1e-6 or d <= 1e-6:
        return []
    base = math.atan2(dy, dx)
    alpha = math.acos(max(-1.0, min(1.0, (r1 - r2) / d)))
    result: list[tuple[Point, Point]] = []
    for sign in (1.0, -1.0):
        ang = base + sign * alpha
        ux, uy = math.cos(ang), math.sin(ang)
        p1 = (c1[0] + r1 * ux, c1[1] + r1 * uy)
        p2 = (c2[0] + r2 * ux, c2[1] + r2 * uy)
        result.append((p1, p2))
    return result


def rect_contains(rect: tuple[float, float, float, float], p: Point, pad: float = 0.0) -> bool:
    x0, y0, x1, y1 = rect
    return x0 - pad <= p[0] <= x1 + pad and y0 - pad <= p[1] <= y1 + pad


def rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])
