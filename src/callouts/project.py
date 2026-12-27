"""Callout project model: parsing, validation, and coordinate handling."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from callouts.themes import DEFAULT_THEME, THEMES

CALLOUT_TYPES = ("leader", "loupe", "ring", "box", "redact", "arrow")

_COMMON_KEYS = {
    "type",
    "start",
    "end",
    "intro",
    "outro",
    "theme",
    "accent",
    "id",
}

_TYPE_KEYS: dict[str, set[str]] = {
    "leader": {"anchor", "label", "title", "detail", "style", "side", "dot"},
    "loupe": {
        "target",
        "loupe",
        "radius",
        "zoom",
        "shape",
        "connectors",
        "loupe_radius",
        "caption",
    },
    "ring": {"target", "radius", "style", "rings", "period"},
    "box": {"rect", "style", "dim", "title", "label_position"},
    "redact": {"rect", "mode", "reveal", "caption", "strength"},
    "arrow": {"from", "to", "curve", "head", "tail_dot"},
}

_REQUIRED: dict[str, tuple[str, ...]] = {
    "leader": ("anchor",),
    "loupe": ("target",),
    "ring": ("target",),
    "box": ("rect",),
    "redact": ("rect",),
    "arrow": ("from", "to"),
}

_CHOICES: dict[str, tuple[str, ...]] = {
    "leader.style": ("elbow", "straight"),
    "leader.side": ("auto", "left", "right", "top", "bottom"),
    "loupe.shape": ("circle", "rect"),
    "ring.style": ("pulse", "reticle"),
    "box.style": ("brackets", "solid", "dashed"),
    "box.label_position": ("top", "bottom"),
    "redact.mode": ("bar", "pixelate", "blur"),
}


class ProjectError(ValueError):
    """Raised when a callout project is invalid."""


def _point(value: Any, name: str) -> tuple[float, float]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        raise ProjectError(f"{name} must be [x, y] numbers")
    return (_number(value[0], name), _number(value[1], name))


def _rect(value: Any, name: str) -> tuple[float, float, float, float]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 4
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        raise ProjectError(f"{name} must be [x, y, width, height] numbers")
    x, y, w, h = (_number(v, name) for v in value)
    if w <= 0 or h <= 0:
        raise ProjectError(f"{name} width and height must be positive")
    return (x, y, w, h)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectError(f"{name} must be a number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ProjectError(f"{name} must be finite") from exc
    if not math.isfinite(result):
        raise ProjectError(f"{name} must be finite")
    return result


@dataclass
class Callout:
    type: str
    data: dict[str, Any]
    start: float = 0.0
    end: float | None = None
    intro: float = 0.9
    outro: float = 0.35
    theme: str | None = None
    accent: str | None = None
    id: str | None = None

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.id:
            out["id"] = self.id
        out.update(self.data)
        out["start"] = self.start
        if self.intro != Callout.intro:
            out["intro"] = self.intro
        if self.outro != Callout.outro:
            out["outro"] = self.outro
        if self.end is not None:
            out["end"] = self.end
        if self.theme:
            out["theme"] = self.theme
        if self.accent:
            out["accent"] = self.accent
        return out


@dataclass
class Project:
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration: float = 5.0
    theme: str = DEFAULT_THEME
    background: str | None = None
    background_color: str | None = None
    units: str = "auto"
    callouts: list[Callout] = field(default_factory=list)
    base_dir: Path | None = None
    source_path: Path | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "duration": self.duration,
            "theme": self.theme,
        }
        if self.background:
            out["background"] = self.background
        if self.background_color:
            out["background_color"] = self.background_color
        if self.units != "auto":
            out["units"] = self.units
        out["callouts"] = [c.to_dict() for c in self.callouts]
        return out


def parse_callout(raw: Any, index: int, duration: float) -> Callout:
    where = f"callouts[{index}]"
    if not isinstance(raw, dict):
        raise ProjectError(f"{where} must be an object")
    ctype = raw.get("type")
    if ctype not in CALLOUT_TYPES:
        raise ProjectError(f"{where}.type must be one of {', '.join(CALLOUT_TYPES)} (got {ctype!r})")
    allowed = _COMMON_KEYS | _TYPE_KEYS[ctype]
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ProjectError(f"{where}: unknown field(s) {', '.join(unknown)} for type {ctype}")
    for key in _REQUIRED[ctype]:
        if key not in raw:
            raise ProjectError(f"{where}: {ctype} requires '{key}'")

    data: dict[str, Any] = {}
    for key in _TYPE_KEYS[ctype]:
        if key not in raw:
            continue
        value = raw[key]
        full = f"{where}.{key}"
        if key in {"anchor", "label", "target", "loupe", "from", "to"}:
            data[key] = _point(value, full)
        elif key == "rect":
            data[key] = _rect(value, full)
        elif key in {
            "radius",
            "zoom",
            "loupe_radius",
            "period",
            "curve",
            "strength",
        }:
            data[key] = _number(value, full)
        elif key in {"rings"}:
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 6:
                raise ProjectError(f"{full} must be an integer 1..6")
            data[key] = value
        elif key in {"connectors", "dim", "reveal", "dot", "head", "tail_dot"}:
            if not isinstance(value, bool):
                raise ProjectError(f"{full} must be true or false")
            data[key] = value
        elif key in {"title", "detail", "caption"}:
            if value is None:
                continue
            if not isinstance(value, (str, int, float)):
                raise ProjectError(f"{full} must be text")
            data[key] = str(value)
        else:
            choices = _CHOICES.get(f"{ctype}.{key}")
            if choices and value not in choices:
                raise ProjectError(f"{full} must be one of {', '.join(choices)}")
            data[key] = value

    start = _number(raw.get("start", 0.0), f"{where}.start")
    end = raw.get("end")
    end_v = None if end is None else _number(end, f"{where}.end")
    if start < 0:
        raise ProjectError(f"{where}.start must be >= 0")
    if end_v is not None and end_v <= start:
        raise ProjectError(f"{where}.end must be greater than start")
    intro = _number(raw.get("intro", Callout.intro), f"{where}.intro")
    outro = _number(raw.get("outro", Callout.outro), f"{where}.outro")
    if intro < 0 or outro < 0:
        raise ProjectError(f"{where}.intro/outro must be >= 0")
    theme = raw.get("theme")
    if theme is not None and theme not in THEMES:
        raise ProjectError(f"{where}.theme unknown: {theme!r}")
    accent = raw.get("accent")
    if accent is not None and not isinstance(accent, str):
        raise ProjectError(f"{where}.accent must be a colour string")
    ident = raw.get("id")
    return Callout(
        type=ctype,
        data=data,
        start=start,
        end=end_v,
        intro=intro,
        outro=outro,
        theme=theme,
        accent=accent,
        id=None if ident is None else str(ident),
    )


def project_from_dict(raw: dict[str, Any], base_dir: Path | None = None) -> Project:
    if not isinstance(raw, dict):
        raise ProjectError("Project must be a JSON/YAML object")
    allowed = {
        "width",
        "height",
        "fps",
        "duration",
        "theme",
        "background",
        "background_color",
        "units",
        "callouts",
        "version",
    }
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ProjectError(f"Unknown project field(s): {', '.join(unknown)}")
    project = Project(base_dir=base_dir)
    for key in ("width", "height", "fps"):
        if key in raw:
            value = raw[key]
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ProjectError(f"{key} must be a positive integer")
            setattr(project, key, value)
    if project.width > 7680 or project.height > 7680:
        raise ProjectError("width/height must be <= 7680")
    if "duration" in raw:
        project.duration = _number(raw["duration"], "duration")
        if project.duration <= 0:
            raise ProjectError("duration must be positive")
    if "theme" in raw:
        if raw["theme"] not in THEMES:
            raise ProjectError(f"Unknown theme {raw['theme']!r}. Choose from: {', '.join(THEMES)}")
        project.theme = raw["theme"]
    if "units" in raw:
        if raw["units"] not in ("auto", "normalized", "px"):
            raise ProjectError("units must be auto, normalized, or px")
        project.units = raw["units"]
    for key in ("background", "background_color"):
        if raw.get(key) is not None:
            if not isinstance(raw[key], str):
                raise ProjectError(f"{key} must be a string")
            setattr(project, key, raw[key])
    callouts = raw.get("callouts", [])
    if not isinstance(callouts, list):
        raise ProjectError("callouts must be a list")
    project.callouts = [parse_callout(c, i, project.duration) for i, c in enumerate(callouts)]
    return project


def load_project(path: str | Path) -> Project:
    p = Path(path)
    if not p.is_file():
        raise ProjectError(f"Project file not found: {p}")
    text = p.read_text(encoding="utf-8")
    try:
        raw = yaml.safe_load(text) if p.suffix.lower() in {".yaml", ".yml"} else json.loads(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ProjectError(f"Could not parse {p.name}: {exc}") from exc
    project = project_from_dict(raw or {}, base_dir=p.resolve().parent)
    project.source_path = p.resolve()
    return project


def uses_pixels(project: Project) -> bool:
    if project.units == "px":
        return True
    if project.units == "normalized":
        return False
    for c in project.callouts:
        for key in ("anchor", "label", "target", "loupe", "from", "to"):
            pt = c.data.get(key)
            if pt and (pt[0] > 1.5 or pt[1] > 1.5):
                return True
        rect = c.data.get("rect")
        if rect and max(rect) > 1.5:
            return True
        for key in ("radius", "loupe_radius"):
            r = c.data.get(key)
            if r is not None and r > 1.5:
                return True
    return False
