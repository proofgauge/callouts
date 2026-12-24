"""Visual themes for callout rendering."""

from __future__ import annotations

from dataclasses import dataclass, replace

from callouts.color import RGB, parse_color


@dataclass(frozen=True)
class Theme:
    name: str
    label: str
    description: str
    accent: RGB
    accent_alt: RGB
    line: RGB
    line_halo: RGB | None
    halo_alpha: float
    card_fill: RGB
    card_alpha: float
    card_border: RGB | None
    card_text: RGB
    card_detail: RGB
    card_radius: float  # fraction of card height
    card_bar: bool  # accent bar on the leading edge
    card_shadow: float
    title_role: str
    detail_role: str
    title_caps: bool
    title_tracking: float  # em
    dot_fill: RGB
    dot_ring: RGB
    loupe_border: RGB
    loupe_ring_outer: RGB | None
    spotlight: float
    redact_fill: RGB
    redact_text: RGB
    stroke: float  # base stroke width at 1080p
    hud_corners: bool


THEMES: dict[str, Theme] = {
    "editorial-vox": Theme(
        name="editorial-vox",
        label="Editorial Vox",
        description="Explainer yellow, near-black label cards, bold grotesk titles.",
        accent=parse_color("#FFD23F"),
        accent_alt=parse_color("#FFFFFF"),
        line=parse_color("#FFD23F"),
        line_halo=parse_color("#0B0B0C"),
        halo_alpha=0.55,
        card_fill=parse_color("#111113"),
        card_alpha=0.94,
        card_border=None,
        card_text=parse_color("#FFFFFF"),
        card_detail=parse_color("#D6D2C8"),
        card_radius=0.10,
        card_bar=True,
        card_shadow=0.45,
        title_role="sans-bold",
        detail_role="sans",
        title_caps=False,
        title_tracking=-0.005,
        dot_fill=parse_color("#FFD23F"),
        dot_ring=parse_color("#111113"),
        loupe_border=parse_color("#FFD23F"),
        loupe_ring_outer=parse_color("#111113"),
        spotlight=0.58,
        redact_fill=parse_color("#0B0B0C"),
        redact_text=parse_color("#FFD23F"),
        stroke=4.0,
        hud_corners=False,
    ),
    "forensic-hud": Theme(
        name="forensic-hud",
        label="Forensic HUD",
        description="Cyan technical HUD, monospace readouts, bracketed panels.",
        accent=parse_color("#4FE3EA"),
        accent_alt=parse_color("#F2B33D"),
        line=parse_color("#4FE3EA"),
        line_halo=parse_color("#02161A"),
        halo_alpha=0.6,
        card_fill=parse_color("#04161B"),
        card_alpha=0.86,
        card_border=parse_color("#4FE3EA"),
        card_text=parse_color("#E6FEFF"),
        card_detail=parse_color("#9ED5D9"),
        card_radius=0.0,
        card_bar=False,
        card_shadow=0.35,
        title_role="mono-bold",
        detail_role="mono",
        title_caps=True,
        title_tracking=0.06,
        dot_fill=parse_color("#04161B"),
        dot_ring=parse_color("#4FE3EA"),
        loupe_border=parse_color("#4FE3EA"),
        loupe_ring_outer=None,
        spotlight=0.62,
        redact_fill=parse_color("#020A0C"),
        redact_text=parse_color("#4FE3EA"),
        stroke=2.6,
        hud_corners=True,
    ),
    "museum-ink": Theme(
        name="museum-ink",
        label="Museum Ink",
        description="Warm paper labels, iron-gall ink lines, gallery serif typography.",
        accent=parse_color("#8E2F2A"),
        accent_alt=parse_color("#B08D57"),
        line=parse_color("#2B2118"),
        line_halo=parse_color("#F6EEDC"),
        halo_alpha=0.75,
        card_fill=parse_color("#F6EEDC"),
        card_alpha=0.97,
        card_border=parse_color("#2B2118"),
        card_text=parse_color("#221A12"),
        card_detail=parse_color("#5B4A38"),
        card_radius=0.04,
        card_bar=False,
        card_shadow=0.35,
        title_role="serif-bold",
        detail_role="serif-italic",
        title_caps=False,
        title_tracking=0.0,
        dot_fill=parse_color("#8E2F2A"),
        dot_ring=parse_color("#F6EEDC"),
        loupe_border=parse_color("#2B2118"),
        loupe_ring_outer=parse_color("#F6EEDC"),
        spotlight=0.5,
        redact_fill=parse_color("#1C1610"),
        redact_text=parse_color("#F6EEDC"),
        stroke=3.0,
        hud_corners=False,
    ),
    "minimal-white": Theme(
        name="minimal-white",
        label="Minimal White",
        description="Hairline white strokes and quiet translucent plates for footage overlays.",
        accent=parse_color("#FFFFFF"),
        accent_alt=parse_color("#E6E6E6"),
        line=parse_color("#FFFFFF"),
        line_halo=parse_color("#000000"),
        halo_alpha=0.35,
        card_fill=parse_color("#0A0A0A"),
        card_alpha=0.55,
        card_border=parse_color("#FFFFFF"),
        card_text=parse_color("#FFFFFF"),
        card_detail=parse_color("#E0E0E0"),
        card_radius=0.08,
        card_bar=False,
        card_shadow=0.25,
        title_role="sans-medium",
        detail_role="sans",
        title_caps=False,
        title_tracking=0.01,
        dot_fill=parse_color("#FFFFFF"),
        dot_ring=parse_color("#FFFFFF"),
        loupe_border=parse_color("#FFFFFF"),
        loupe_ring_outer=None,
        spotlight=0.55,
        redact_fill=parse_color("#050505"),
        redact_text=parse_color("#FFFFFF"),
        stroke=2.4,
        hud_corners=False,
    ),
}

DEFAULT_THEME = "editorial-vox"


def get_theme(name: str | None) -> Theme:
    key = (name or DEFAULT_THEME).strip().lower()
    if key not in THEMES:
        raise ValueError(f"Unknown theme {name!r}. Choose from: {', '.join(THEMES)}")
    return THEMES[key]


def theme_with_accent(theme: Theme, accent: str | None) -> Theme:
    if not accent:
        return theme
    rgb = parse_color(accent)
    return replace(theme, accent=rgb, line=rgb, dot_fill=rgb, loupe_border=rgb)
