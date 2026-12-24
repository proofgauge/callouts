#!/usr/bin/env python3
"""Build docs/proof-sheet.png and docs/demo.gif."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callouts.export import iter_composited_frames  # noqa: E402
from callouts.fonts import load_font  # noqa: E402
from callouts.presets import preset_project  # noqa: E402
from callouts.project import project_from_dict  # noqa: E402
from callouts.render import render_frame  # noqa: E402

DOCS = ROOT / "docs"

PANELS = [
    ("watch", "editorial-vox", "Leader · Loupe · Box · Ring"),
    ("circuit", "forensic-hud", "Box · Leader · Loupe (rect) · Ring"),
    ("map", "museum-ink", "Leader · Loupe · Ring · Arrow"),
    ("street", "minimal-white", "Redact (pixelate / bar) · Box · Arrow · Leader"),
]

THEME_SCENES = {
    "editorial-vox": "watch",
    "forensic-hud": "circuit",
    "museum-ink": "map",
    "minimal-white": "street",
}


def theme_project(theme: str, scene: str | None = None):
    scene = scene or THEME_SCENES[theme]
    data = preset_project(scene).to_dict()
    data["theme"] = theme
    for c in data["callouts"]:
        c.pop("theme", None)
    data["background"] = f"sample:{scene}"
    return project_from_dict(data)


def build_proof_sheet() -> Path:
    pw, ph = 1280, 720
    margin, gap, header, caption = 56, 40, 190, 54
    sw, sh = 608, 342
    strip_title = 70
    width = margin * 2 + pw * 2 + gap
    strip_top = header + (ph + caption) * 2 + gap + 20
    height = strip_top + strip_title + sh + caption + margin
    sheet = Image.new("RGB", (width, height), (14, 15, 19))
    d = ImageDraw.Draw(sheet)
    title_f = load_font("sans-black", 64)
    sub_f = load_font("sans", 28)
    cap_f = load_font("sans-bold", 26)
    small_f = load_font("sans", 22)
    d.text((margin, 48), "callouts", font=title_f, fill=(245, 197, 66))
    tw = d.textlength("callouts", font=title_f)
    d.text((margin + tw + 22, 70), "1.0.0  ·  proof sheet", font=sub_f, fill=(200, 204, 214))
    d.text(
        (margin, 132),
        "Six animated annotation primitives across four themes, rendered on CPU with 2× supersampling.",
        font=sub_f,
        fill=(150, 156, 170),
    )
    for i, (preset, theme, kinds) in enumerate(PANELS):
        col, row = i % 2, i // 2
        x = margin + col * (pw + gap)
        y = header + row * (ph + caption + gap)
        project = preset_project(preset)
        frame = render_frame(project, project.duration - 0.4, (pw, ph)).convert("RGB")
        sheet.paste(frame, (x, y))
        d.rectangle((x - 1, y - 1, x + pw, y + ph), outline=(52, 56, 68), width=2)
        d.text((x, y + ph + 12), f"{preset}  ·  {theme}", font=cap_f, fill=(236, 238, 244))
        lw = d.textlength(f"{preset}  ·  {theme}", font=cap_f)
        d.text((x + lw + 18, y + ph + 15), kinds, font=small_f, fill=(150, 156, 170))

    d.text((margin, strip_top), "One scene, four themes", font=cap_f, fill=(236, 238, 244))
    for i, theme in enumerate(THEME_SCENES):
        x = margin + i * (sw + 24)
        y = strip_top + strip_title
        project = theme_project(theme, "watch")
        frame = render_frame(project, project.duration - 0.4, (sw, sh)).convert("RGB")
        sheet.paste(frame, (x, y))
        d.rectangle((x - 1, y - 1, x + sw, y + sh), outline=(52, 56, 68), width=2)
        d.text((x, y + sh + 12), theme, font=small_f, fill=(200, 204, 214))
    DOCS.mkdir(exist_ok=True)
    out = DOCS / "proof-sheet.png"
    sheet.save(out, optimize=True)
    return out


def build_demo_gif() -> Path:
    fps = 15
    size = (480, 270)
    segments = []
    for preset, _, _ in PANELS:
        project = replace(preset_project(preset), fps=fps)
        segments.append(list(iter_composited_frames(project, size, supersample=2, fps=fps)))
    frames: list[Image.Image] = []
    fade = 6
    for idx, seg in enumerate(segments):
        rgb = [f.convert("RGB") for f in seg]
        if idx > 0 and frames:
            prev = frames[-1]
            for k in range(1, fade + 1):
                frames.append(Image.blend(prev, rgb[0], k / (fade + 1)))
        frames.extend(rgb)
        if idx == len(segments) - 1:
            frames.extend([rgb[-1]] * 10)
    DOCS.mkdir(exist_ok=True)
    out = DOCS / "demo.gif"
    with tempfile.TemporaryDirectory() as tmp:
        for i, f in enumerate(frames):
            f.save(Path(tmp) / f"f_{i:05d}.png")
        palette = Path(tmp) / "palette.png"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                f"{tmp}/f_%05d.png",
                "-vf",
                "palettegen=stats_mode=diff",
                str(palette),
            ],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-framerate",
                str(fps),
                "-i",
                f"{tmp}/f_%05d.png",
                "-i",
                str(palette),
                "-lavfi",
                "paletteuse=dither=sierra2_4a:diff_mode=rectangle",
                "-loop",
                "0",
                str(out),
            ],
            check=True,
        )
    return out


if __name__ == "__main__":
    which = sys.argv[1:] or ["sheet", "gif"]
    if "sheet" in which:
        print(build_proof_sheet())
    if "gif" in which:
        print(build_demo_gif())
