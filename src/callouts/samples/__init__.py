"""Procedurally generated sample visuals (no external assets, fully deterministic)."""

from __future__ import annotations

from collections.abc import Callable

from PIL import Image

from callouts.samples.scenes import (
    circuit_board,
    manuscript_map,
    street_scene,
    watch_movement,
)

SAMPLES: dict[str, Callable[[int, int], Image.Image]] = {
    "watch": watch_movement,
    "circuit": circuit_board,
    "map": manuscript_map,
    "street": street_scene,
}


def list_samples() -> tuple[str, ...]:
    return tuple(SAMPLES)


def generate_sample(name: str, width: int = 1920, height: int = 1080) -> Image.Image:
    key = name.strip().lower()
    if key.startswith("sample:"):
        key = key[len("sample:") :]
    if key not in SAMPLES:
        raise ValueError(f"Unknown sample {name!r}. Choose from: {', '.join(SAMPLES)}")
    return SAMPLES[key](width, height)
