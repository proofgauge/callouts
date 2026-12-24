"""Easing curves and per-callout timing helpers."""

from __future__ import annotations

import math


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def linear(t: float) -> float:
    return clamp(t)


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t)
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - (-2.0 * t + 2.0) ** 3 / 2.0


def ease_out_quart(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 4


def ease_out_back(t: float, overshoot: float = 1.4) -> float:
    t = clamp(t)
    c1 = overshoot
    c3 = c1 + 1.0
    return 1.0 + c3 * (t - 1.0) ** 3 + c1 * (t - 1.0) ** 2


def ease_in_cubic(t: float) -> float:
    t = clamp(t)
    return t * t * t


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def pulse(t: float, period: float = 1.6) -> float:
    """Smooth 0..1..0 oscillation."""
    if period <= 0:
        return 0.0
    return 0.5 - 0.5 * math.cos(2.0 * math.pi * (t / period))


def span(local: float, start: float, end: float) -> float:
    """Normalised progress of ``local`` inside [start, end]."""
    if end <= start:
        return 1.0 if local >= end else 0.0
    return clamp((local - start) / (end - start))
