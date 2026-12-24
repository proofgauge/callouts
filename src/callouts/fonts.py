"""Cross-platform font discovery. Prefers bundled-quality system fonts, falls back safely."""

from __future__ import annotations

import contextlib
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

_G = "/usr/share/fonts/truetype/sand-box/google"

# role -> list of (path, variable axes or None)
_ROLES: dict[str, list[tuple[str, tuple[float, ...] | None]]] = {
    "sans": [
        (f"{_G}/Inter/Inter-VariableFont_opsz,wght.ttf", (24, 450)),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", None),
        ("C:/Windows/Fonts/segoeui.ttf", None),
        ("/Library/Fonts/Arial.ttf", None),
    ],
    "sans-medium": [
        (f"{_G}/Inter/Inter-VariableFont_opsz,wght.ttf", (24, 560)),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", None),
    ],
    "sans-bold": [
        (f"{_G}/Inter/Inter-VariableFont_opsz,wght.ttf", (28, 720)),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", None),
        ("C:/Windows/Fonts/segoeuib.ttf", None),
        ("/Library/Fonts/Arial Bold.ttf", None),
    ],
    "sans-black": [
        (f"{_G}/Inter/Inter-VariableFont_opsz,wght.ttf", (32, 860)),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", None),
    ],
    "serif": [
        (f"{_G}/Cormorant Garamond/CormorantGaramond-VariableFont_wght.ttf", (600,)),
        ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", None),
        ("C:/Windows/Fonts/georgia.ttf", None),
    ],
    "serif-bold": [
        (f"{_G}/Cormorant Garamond/CormorantGaramond-VariableFont_wght.ttf", (700,)),
        ("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", None),
        ("C:/Windows/Fonts/georgiab.ttf", None),
    ],
    "serif-italic": [
        (f"{_G}/Cormorant Garamond/CormorantGaramond-Italic-VariableFont_wght.ttf", (560,)),
        ("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", None),
    ],
    "mono": [
        (f"{_G}/IBM Plex Mono/IBMPlexMono-Regular.ttf", None),
        ("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", None),
        ("C:/Windows/Fonts/consola.ttf", None),
    ],
    "mono-medium": [
        (f"{_G}/IBM Plex Mono/IBMPlexMono-Medium.ttf", None),
        ("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", None),
    ],
    "mono-bold": [
        (f"{_G}/IBM Plex Mono/IBMPlexMono-SemiBold.ttf", None),
        ("/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf", None),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", None),
    ],
}


def roles() -> tuple[str, ...]:
    return tuple(_ROLES)


@lru_cache(maxsize=256)
def load_font(role: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = max(6, int(size))
    for path, axes in _ROLES.get(role, _ROLES["sans"]):
        if not Path(path).is_file():
            continue
        try:
            font = ImageFont.truetype(path, size=size)
        except OSError:
            continue
        if axes:
            with contextlib.suppress(OSError, AttributeError, ValueError):
                font.set_variation_by_axes(list(axes))
        return font
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # pragma: no cover - very old Pillow
        return ImageFont.load_default()


def text_width(font: ImageFont.ImageFont, text: str, tracking: float = 0.0) -> float:
    if not text:
        return 0.0
    width = float(font.getlength(text))
    if tracking:
        width += tracking * (len(text) - 1)
    return width


def line_height(font: ImageFont.ImageFont) -> int:
    ascent, descent = font.getmetrics()
    return ascent + descent
