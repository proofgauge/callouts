"""Built-in showcase projects for demos, the studio, and documentation assets."""

from __future__ import annotations

from typing import Any

from callouts.project import Project, project_from_dict

PRESETS: dict[str, dict[str, Any]] = {
    "watch": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "duration": 5.0,
        "theme": "editorial-vox",
        "background": "sample:watch",
        "callouts": [
            {
                "type": "leader",
                "anchor": [0.405, 0.40],
                "label": [0.25, 0.19],
                "title": "Third wheel",
                "detail": "Steps the speed down toward the escapement",
                "start": 0.2,
            },
            {
                "type": "leader",
                "anchor": [0.392, 0.372],
                "label": [0.20, 0.66],
                "title": "Blued screw",
                "style": "straight",
                "detail": "Heat-tempered steel",
                "start": 0.7,
            },
            {
                "type": "loupe",
                "target": [0.557, 0.437],
                "loupe": [0.84, 0.66],
                "radius": 0.055,
                "zoom": 2.6,
                "caption": "2.6x detail",
                "start": 1.4,
            },
            {
                "type": "box",
                "rect": [0.405, 0.665, 0.19, 0.29],
                "title": "Balance & hairspring",
                "start": 2.0,
            },
            {
                "type": "ring",
                "target": [0.50, 0.52],
                "radius": 0.05,
                "start": 2.5,
            },
        ],
    },
    "circuit": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "duration": 5.0,
        "theme": "forensic-hud",
        "background": "sample:circuit",
        "callouts": [
            {
                "type": "box",
                "rect": [0.35, 0.28, 0.28, 0.44],
                "style": "brackets",
                "title": "U1 · PX-7420 SoC",
                "start": 0.1,
            },
            {
                "type": "leader",
                "anchor": [0.285, 0.60],
                "label": [0.20, 0.86],
                "title": "C12 bulk capacitor",
                "detail": "Smooths the 3V3 rail",
                "start": 0.6,
            },
            {
                "type": "loupe",
                "target": [0.51, 0.145],
                "loupe": [0.895, 0.84],
                "radius": 0.045,
                "zoom": 2.0,
                "shape": "rect",
                "caption": "25.000 MHz",
                "start": 1.1,
            },
            {
                "type": "ring",
                "target": [0.905, 0.36],
                "radius": 0.075,
                "style": "reticle",
                "start": 2.0,
            },
            {
                "type": "leader",
                "anchor": [0.905, 0.36],
                "label": [0.66, 0.40],
                "title": "C7",
                "detail": "Decoupling",
                "start": 2.3,
            },
        ],
    },
    "map": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "duration": 5.0,
        "theme": "museum-ink",
        "background": "sample:map",
        "callouts": [
            {
                "type": "leader",
                "anchor": [0.56, 0.30],
                "label": [0.80, 0.17],
                "title": "Compass rose",
                "detail": "Thirty-two rhumb directions",
                "start": 0.2,
            },
            {
                "type": "loupe",
                "target": [0.592, 0.437],
                "loupe": [0.88, 0.56],
                "radius": 0.06,
                "zoom": 2.5,
                "start": 0.9,
            },
            {
                "type": "ring",
                "target": [0.22, 0.70],
                "radius": 0.04,
                "start": 1.5,
            },
            {
                "type": "leader",
                "anchor": [0.22, 0.70],
                "label": [0.12, 0.88],
                "title": "Western node",
                "detail": "Origin of the rhumb lines",
                "start": 1.7,
            },
            {
                "type": "arrow",
                "from": [0.36, 0.22],
                "to": [0.30, 0.36],
                "curve": 0.3,
                "start": 2.2,
            },
        ],
    },
    "street": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "duration": 5.0,
        "theme": "minimal-white",
        "background": "sample:street",
        "callouts": [
            {
                "type": "redact",
                "rect": [0.178, 0.470, 0.045, 0.068],
                "mode": "pixelate",
                "start": 0.3,
            },
            {
                "type": "redact",
                "rect": [0.556, 0.891, 0.051, 0.022],
                "mode": "bar",
                "start": 0.8,
            },
            {
                "type": "box",
                "rect": [0.545, 0.79, 0.315, 0.18],
                "style": "brackets",
                "title": "Vehicle of interest",
                "label_position": "top",
                "start": 1.2,
            },
            {
                "type": "leader",
                "anchor": [0.20, 0.62],
                "label": [0.30, 0.30],
                "title": "Person A",
                "detail": "Face obscured for privacy",
                "start": 1.6,
            },
            {
                "type": "arrow",
                "from": [0.40, 0.70],
                "to": [0.53, 0.82],
                "curve": -0.25,
                "start": 2.2,
            },
        ],
    },
}


def list_project_presets() -> tuple[str, ...]:
    return tuple(PRESETS)


def preset_project(name: str) -> Project:
    key = name.strip().lower()
    if key not in PRESETS:
        raise ValueError(f"Unknown preset {name!r}. Choose from: {', '.join(PRESETS)}")
    import copy

    return project_from_dict(copy.deepcopy(PRESETS[key]))
