"""Shared texture helpers for sample scenes."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter


def noise(width: int, height: int, seed: int, blur: float = 0.0, octaves: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((height, width), dtype=np.float32)
    amp = 1.0
    total = 0.0
    for o in range(octaves):
        small_w = max(2, width // (2 ** (octaves - o + 1)))
        small_h = max(2, height // (2 ** (octaves - o + 1)))
        base = rng.random((small_h, small_w)).astype(np.float32)
        img = Image.fromarray((base * 255).astype(np.uint8)).resize((width, height), Image.Resampling.BICUBIC)
        if blur > 0:
            img = img.filter(ImageFilter.GaussianBlur(blur))
        acc += amp * (np.asarray(img).astype(np.float32) / 255.0)
        total += amp
        amp *= 0.5
    return acc / total


def fine_grain(width: int, height: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.normal(0.0, 1.0, (height, width)).astype(np.float32)


def vignette(width: int, height: int, strength: float = 0.5) -> np.ndarray:
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = (xs / max(1, width - 1) - 0.5) * 2.0
    ny = (ys / max(1, height - 1) - 0.5) * 2.0
    r = np.sqrt(nx * nx * 0.9 + ny * ny)
    return 1.0 - strength * np.clip((r - 0.35) / 1.0, 0.0, 1.0) ** 1.6


def to_image(rgb: np.ndarray) -> Image.Image:
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")
