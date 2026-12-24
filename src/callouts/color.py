"""Colour parsing utilities."""

from __future__ import annotations

RGB = tuple[int, int, int]
RGBA = tuple[int, int, int, int]

_NAMED: dict[str, str] = {
    "white": "#FFFFFF",
    "black": "#000000",
    "yellow": "#FFD84A",
    "red": "#E5484D",
    "cyan": "#5CE1E6",
    "amber": "#F0B429",
    "ink": "#2A2118",
}


def parse_color(value: str | RGB | RGBA | None, default: RGB = (255, 255, 255)) -> RGB:
    if value is None:
        return default
    if isinstance(value, (tuple, list)):
        if len(value) < 3:
            raise ValueError(f"Invalid colour: {value!r}")
        return (int(value[0]), int(value[1]), int(value[2]))
    text = str(value).strip().lower()
    text = _NAMED.get(text, text)
    text = text.removeprefix("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) not in (6, 8):
        raise ValueError(f"Invalid colour: {value!r}")
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError as exc:
        raise ValueError(f"Invalid colour: {value!r}") from exc


def with_alpha(color: RGB, alpha: float) -> RGBA:
    a = round(max(0.0, min(1.0, alpha)) * 255)
    return (color[0], color[1], color[2], a)


def mix(a: RGB, b: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def luminance(color: RGB) -> float:
    r, g, b = (c / 255.0 for c in color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def to_hex(color: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*color)
