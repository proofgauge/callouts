"""Rich procedural sample scenes used by presets, the studio, and documentation assets."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from callouts.fonts import load_font
from callouts.samples.common import fine_grain, noise, to_image, vignette

SS = 2  # supersampling factor for vector-like shapes


def _gear_polygon(
    cx: float, cy: float, radius: float, teeth: int, depth: float, phase: float = 0.0
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    steps = teeth * 8
    for i in range(steps):
        a = phase + 2 * math.pi * i / steps
        tooth = (i % 8) in (1, 2, 3, 4)
        r = radius + (depth if tooth else 0.0)
        # soften tooth edges
        if (i % 8) in (1, 4):
            r = radius + depth * 0.85
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _brushed_metal(w: int, h: int, cx: float, cy: float, base: tuple[int, int, int], seed: int) -> np.ndarray:
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    ang = np.arctan2(ys - cy, xs - cx)
    radial = np.sin(ang * 140.0) * 0.5 + np.sin(ang * 377.0 + 1.3) * 0.3
    rng = np.random.default_rng(seed)
    jitter = rng.normal(0, 1, 720).astype(np.float32)
    idx = ((ang + math.pi) / (2 * math.pi) * 719).astype(np.int32)
    brushed = radial * 0.55 + jitter[idx] * 0.45
    light = 0.78 + 0.30 * np.cos(ang - math.radians(-125)) * 0.5 + 0.15
    dist = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2) / (max(w, h) * 0.5)
    shade = light - 0.18 * dist
    out = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        out[..., c] = base[c] * shade + brushed * 9.0
    return out


def watch_movement(width: int = 1920, height: int = 1080) -> Image.Image:
    """Macro photograph-like mechanical watch movement: bridges, gears, jewels, screws."""
    w, h = width * SS, height * SS
    s = h / 1080.0
    cx, cy = w * 0.50, h * 0.52
    plate_r = h * 0.47

    bg = np.zeros((h, w, 3), dtype=np.float32)
    bg[:] = (22, 21, 20)
    bg += noise(w, h, 11, octaves=3)[..., None] * 14.0
    img = to_image(bg)

    metal = _brushed_metal(w, h, cx, cy, (176, 150, 104), 5)
    plate = to_image(metal)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((cx - plate_r, cy - plate_r, cx + plate_r, cy + plate_r), fill=255)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse(
        (cx - plate_r + 10 * s, cy - plate_r + 18 * s, cx + plate_r + 10 * s, cy + plate_r + 18 * s),
        fill=(0, 0, 0, 170),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(22 * s))
    img = img.convert("RGBA")
    img.alpha_composite(shadow)
    img.paste(plate, (0, 0), mask)
    img = img.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")

    # Outer rim and engraved minute track.
    d.ellipse(
        (cx - plate_r, cy - plate_r, cx + plate_r, cy + plate_r),
        outline=(92, 74, 44),
        width=int(5 * s),
    )
    for i in range(120):
        a = 2 * math.pi * i / 120
        r0 = plate_r * (0.93 if i % 5 else 0.905)
        r1 = plate_r * 0.965
        d.line(
            (
                cx + r0 * math.cos(a),
                cy + r0 * math.sin(a),
                cx + r1 * math.cos(a),
                cy + r1 * math.sin(a),
            ),
            fill=(70, 56, 34, 200),
            width=int((3 if i % 5 == 0 else 1.6) * s),
        )

    # Bridges: darker rhodium-toned plates with brushed finish.
    bridges = [
        [(-0.40, -0.30), (-0.05, -0.42), (0.12, -0.22), (-0.02, -0.02), (-0.36, -0.06)],
        [(0.10, -0.40), (0.40, -0.30), (0.44, 0.02), (0.20, 0.10), (0.06, -0.14)],
        [(-0.42, 0.08), (-0.12, 0.02), (0.02, 0.18), (-0.10, 0.40), (-0.38, 0.36)],
        [(0.08, 0.20), (0.38, 0.12), (0.40, 0.34), (0.16, 0.44), (0.02, 0.34)],
    ]
    bridge_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bridge_layer)
    rhodium = _brushed_metal(w, h, cx, cy, (196, 194, 188), 9)
    rhodium_img = to_image(rhodium)
    for poly in bridges:
        pts = [(cx + x * plate_r, cy + y * plate_r) for x, y in poly]
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(sh).polygon([(x + 6 * s, y + 10 * s) for x, y in pts], fill=(0, 0, 0, 150))
        img = img.convert("RGBA")
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9 * s)))
        img = img.convert("RGB")
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).polygon(pts, fill=255)
        img.paste(rhodium_img, (0, 0), m)
        bd.line(pts + [pts[0]], fill=(90, 88, 84, 255), width=int(3 * s), joint="curve")
        # Côtes de Genève stripes
        stripes = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(stripes)
        spacing = 46 * s
        k = -w
        while k < w * 2:
            sd.line((k, 0, k - h, h), fill=(255, 255, 255, 26), width=int(spacing * 0.45))
            k += spacing
        stripes.putalpha(
            Image.fromarray((np.asarray(stripes.getchannel("A")) * (np.asarray(m) / 255.0)).astype(np.uint8))
        )
        img = img.convert("RGBA")
        img.alpha_composite(stripes)
        img = img.convert("RGB")
    img = img.convert("RGBA")
    img.alpha_composite(bridge_layer)
    img = img.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")

    def gear(gx: float, gy: float, radius: float, teeth: int, color, spokes: int = 5, phase=0.0):
        gx, gy = cx + gx * plate_r, cy + gy * plate_r
        radius *= plate_r
        pts = _gear_polygon(gx, gy, radius, teeth, radius * 0.13, phase)
        d.polygon([(x + 4 * s, y + 7 * s) for x, y in pts], fill=(0, 0, 0, 110))
        d.polygon(pts, fill=color, outline=(96, 70, 28))
        # circular graining
        for rr in np.linspace(radius * 0.35, radius * 0.95, 9):
            d.ellipse((gx - rr, gy - rr, gx + rr, gy + rr), outline=(255, 236, 190, 40), width=int(1.4 * s))
        inner = radius * 0.62
        d.ellipse((gx - inner, gy - inner, gx + inner, gy + inner), fill=(40, 34, 26))
        for k in range(spokes):
            a = phase + 2 * math.pi * k / spokes
            d.line(
                (gx, gy, gx + radius * 0.92 * math.cos(a), gy + radius * 0.92 * math.sin(a)),
                fill=color,
                width=int(radius * 0.16),
            )
        hub = radius * 0.2
        d.ellipse((gx - hub, gy - hub, gx + hub, gy + hub), fill=color, outline=(96, 70, 28))
        pin = radius * 0.07
        d.ellipse((gx - pin, gy - pin, gx + pin, gy + pin), fill=(60, 48, 30))

    gold = (214, 176, 96)
    gear(-0.20, -0.20, 0.27, 30, gold, 5, 0.1)
    gear(0.22, -0.16, 0.22, 26, (206, 168, 92), 4, 0.3)
    gear(-0.22, 0.22, 0.20, 24, (222, 184, 104), 5, 0.0)
    gear(0.20, 0.26, 0.17, 20, (200, 162, 88), 4, 0.2)
    gear(0.02, 0.02, 0.12, 16, (226, 190, 112), 3, 0.4)

    # Balance wheel with hairspring at lower right.
    bx, by, br = cx + 0.02 * plate_r, cy + 0.50 * plate_r, plate_r * 0.25
    by = min(by, h - br - 8 * s)
    d.ellipse((bx - br + 4 * s, by - br + 8 * s, bx + br + 4 * s, by + br + 8 * s), fill=(0, 0, 0, 120))
    d.ellipse((bx - br, by - br, bx + br, by + br), outline=(222, 196, 140), width=int(br * 0.13))
    for k in range(3):
        a = 2 * math.pi * k / 3 + 0.4
        d.line((bx, by, bx + br * math.cos(a), by + br * math.sin(a)), fill=(222, 196, 140), width=int(br * 0.08))
    for k in range(12):
        a = 2 * math.pi * k / 12
        rr = br * 1.0
        sx, sy = bx + rr * math.cos(a), by + rr * math.sin(a)
        sw = br * 0.07
        d.ellipse((sx - sw, sy - sw, sx + sw, sy + sw), fill=(180, 150, 80))
    spring = []
    for i in range(420):
        t = i / 419
        a = t * 2 * math.pi * 7
        rr = br * (0.10 + 0.55 * t)
        spring.append((bx + rr * math.cos(a), by + rr * math.sin(a)))
    d.line(spring, fill=(90, 120, 170), width=max(1, int(2.2 * s)))

    def screw(sx: float, sy: float, radius: float, blued: bool = False):
        sx, sy = cx + sx * plate_r, cy + sy * plate_r
        radius *= plate_r
        d.ellipse(
            (sx - radius + 2 * s, sy - radius + 4 * s, sx + radius + 2 * s, sy + radius + 4 * s), fill=(0, 0, 0, 120)
        )
        fill = (52, 70, 140) if blued else (188, 186, 180)
        d.ellipse((sx - radius, sy - radius, sx + radius, sy + radius), fill=fill, outline=(60, 60, 64))
        d.ellipse(
            (sx - radius * 0.8, sy - radius * 0.8, sx + radius * 0.8, sy + radius * 0.8),
            outline=(255, 255, 255, 70) if not blued else (140, 160, 230, 90),
            width=int(2 * s),
        )
        d.line(
            (sx - radius * 0.78, sy + radius * 0.25, sx + radius * 0.78, sy - radius * 0.25),
            fill=(30, 30, 34) if not blued else (16, 22, 60),
            width=int(radius * 0.22),
        )

    def jewel(jx: float, jy: float, radius: float):
        jx, jy = cx + jx * plate_r, cy + jy * plate_r
        radius *= plate_r
        d.ellipse(
            (jx - radius * 1.45, jy - radius * 1.45, jx + radius * 1.45, jy + radius * 1.45),
            fill=(214, 176, 80),
            outline=(120, 90, 36),
            width=int(2 * s),
        )
        d.ellipse((jx - radius, jy - radius, jx + radius, jy + radius), fill=(150, 14, 40))
        d.ellipse(
            (jx - radius * 0.62, jy - radius * 0.7, jx + radius * 0.1, jy - radius * 0.1),
            fill=(236, 90, 110, 200),
        )
        d.ellipse((jx - radius * 0.2, jy - radius * 0.2, jx + radius * 0.2, jy + radius * 0.2), fill=(50, 6, 14))

    screw(-0.33, -0.25, 0.045, blued=True)
    screw(-0.08, -0.33, 0.045)
    screw(0.36, -0.22, 0.045, blued=True)
    screw(0.30, 0.02, 0.04)
    screw(-0.36, 0.28, 0.045)
    screw(-0.14, 0.33, 0.04, blued=True)
    screw(0.33, 0.28, 0.045, blued=True)
    jewel(-0.20, -0.20, 0.035)
    jewel(0.22, -0.16, 0.032)
    jewel(0.02, 0.02, 0.028)

    # Engraving on the left bridge.
    font = load_font("serif", int(30 * s))
    d.text((cx - 0.30 * plate_r, cy - 0.05 * plate_r), "21 JEWELS", font=font, fill=(70, 68, 64, 210), anchor="lm")

    arr = np.asarray(img).astype(np.float32)
    arr *= vignette(w, h, 0.55)[..., None]
    arr += fine_grain(w, h, 3)[..., None] * 2.2
    out = to_image(arr)
    return out.resize((width, height), Image.Resampling.LANCZOS)


def circuit_board(width: int = 1920, height: int = 1080) -> Image.Image:
    """Macro photo-like populated PCB: solder mask, copper traces, ICs, passives."""
    w, h = width * SS, height * SS
    s = h / 1080.0
    rng = np.random.default_rng(21)

    base = np.zeros((h, w, 3), dtype=np.float32)
    base[:] = (16, 74, 52)
    n = noise(w, h, 31, octaves=4)
    base[..., 0] += (n - 0.5) * 10
    base[..., 1] += (n - 0.5) * 26
    base[..., 2] += (n - 0.5) * 14
    img = to_image(base).convert("RGBA")

    traces = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(traces)
    grid = 26 * s
    trace_color = (64, 150, 112, 150)
    for _ in range(150):
        x = float(rng.integers(0, w // int(grid)) * grid)
        y = float(rng.integers(0, h // int(grid)) * grid)
        pts = [(x, y)]
        direction = int(rng.integers(0, 4))
        for _seg in range(int(rng.integers(2, 6))):
            length = float(rng.integers(3, 16) * grid)
            dx, dy = [(1, 0), (-1, 0), (0, 1), (0, -1)][direction]
            x, y = x + dx * length, y + dy * length
            pts.append((x, y))
            # 45-degree turns look like real PCB routing
            if rng.random() < 0.5:
                diag = float(rng.integers(1, 4) * grid)
                x, y = x + dx * diag * 0 + (diag if direction >= 2 else 0), y
            direction = (direction + (1 if rng.random() < 0.5 else 3)) % 4
        td.line(pts, fill=trace_color, width=int((3 if rng.random() < 0.8 else 6) * s), joint="curve")
        for px, py in (pts[0], pts[-1]):
            r = 6 * s
            td.ellipse((px - r, py - r, px + r, py + r), fill=(120, 190, 150, 170))
            td.ellipse((px - r * 0.45, py - r * 0.45, px + r * 0.45, py + r * 0.45), fill=(10, 40, 30, 220))
    img.alpha_composite(traces)

    d = ImageDraw.Draw(img, "RGBA")

    def shadow_rect(box, blur, alpha=150, off=(5, 9)):
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rectangle(
            (box[0] + off[0] * s, box[1] + off[1] * s, box[2] + off[0] * s, box[3] + off[1] * s),
            fill=(0, 0, 0, alpha),
        )
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur * s)))

    def chip(x0, y0, x1, y1, label, pins_per_side=12, sub=None):
        box = (x0 * w, y0 * h, x1 * w, y1 * h)
        shadow_rect(box, 10)
        dd = ImageDraw.Draw(img, "RGBA")
        # pins
        pw = (box[3] - box[1]) / (pins_per_side * 2.0)
        for i in range(pins_per_side):
            py = box[1] + (i + 0.5) * (box[3] - box[1]) / pins_per_side
            for side in (-1, 1):
                px = box[0] if side < 0 else box[2]
                dd.rectangle(
                    (
                        px - 16 * s if side < 0 else px - 2 * s,
                        py - pw * 0.32,
                        px + 2 * s if side < 0 else px + 16 * s,
                        py + pw * 0.32,
                    ),
                    fill=(196, 198, 200),
                )
        dd.rounded_rectangle(box, radius=6 * s, fill=(26, 26, 28))
        dd.rounded_rectangle(
            (box[0] + 3 * s, box[1] + 3 * s, box[2] - 3 * s, box[3] - 3 * s),
            radius=5 * s,
            outline=(48, 48, 52),
            width=int(2 * s),
        )
        pr = 9 * s
        dd.ellipse(
            (box[0] + 14 * s, box[1] + 14 * s, box[0] + 14 * s + pr, box[1] + 14 * s + pr),
            fill=(12, 12, 14),
            outline=(60, 60, 64),
        )
        f = load_font("mono-medium", int((box[3] - box[1]) * 0.13))
        cxm, cym = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        dd.text((cxm, cym - ((box[3] - box[1]) * 0.07 if sub else 0)), label, font=f, fill=(176, 176, 172), anchor="mm")
        if sub:
            f2 = load_font("mono", int((box[3] - box[1]) * 0.09))
            dd.text((cxm, cym + (box[3] - box[1]) * 0.08), sub, font=f2, fill=(140, 140, 138), anchor="mm")

    def resistor(x, y, length, vertical=False, code="103"):
        x, y, length = x * w, y * h, length * w
        hgt = length * 0.42
        if vertical:
            length, hgt = hgt, length
        box = (x, y, x + length, y + hgt)
        shadow_rect(box, 5, 120, (3, 5))
        dd = ImageDraw.Draw(img, "RGBA")
        dd.rectangle(box, fill=(28, 28, 30))
        cap = length * 0.16 if not vertical else hgt * 0.16
        if not vertical:
            dd.rectangle((box[0], box[1], box[0] + cap, box[3]), fill=(170, 172, 176))
            dd.rectangle((box[2] - cap, box[1], box[2], box[3]), fill=(170, 172, 176))
        else:
            dd.rectangle((box[0], box[1], box[2], box[1] + cap), fill=(170, 172, 176))
            dd.rectangle((box[0], box[3] - cap, box[2], box[3]), fill=(170, 172, 176))
        f = load_font("mono", int(min(length, hgt) * 0.42))
        dd.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), code, font=f, fill=(210, 210, 206), anchor="mm")

    def capacitor(x, y, r, top=(60, 64, 72)):
        x, y, r = x * w, y * h, r * h
        dd = ImageDraw.Draw(img, "RGBA")
        dd.ellipse((x - r + 5 * s, y - r + 8 * s, x + r + 5 * s, y + r + 8 * s), fill=(0, 0, 0, 130))
        dd.ellipse((x - r, y - r, x + r, y + r), fill=(150, 152, 156))
        dd.ellipse((x - r * 0.9, y - r * 0.9, x + r * 0.9, y + r * 0.9), fill=top)
        dd.pieslice((x - r * 0.9, y - r * 0.9, x + r * 0.9, y + r * 0.9), 200, 340, fill=(110, 114, 122))
        dd.arc(
            (x - r * 0.7, y - r * 0.7, x + r * 0.7, y + r * 0.7), 120, 200, fill=(200, 204, 210, 120), width=int(3 * s)
        )

    chip(0.36, 0.30, 0.62, 0.70, "PX-7420", 14, "CORTEX A53")
    chip(0.08, 0.12, 0.25, 0.36, "MEM", 8, "512MB")
    chip(0.72, 0.55, 0.92, 0.80, "PMIC", 10)
    chip(0.70, 0.10, 0.84, 0.24, "RF", 6)
    for i, code in enumerate(("103", "472", "220", "000")):
        resistor(0.08 + i * 0.0, 0.50 + i * 0.09, 0.075, code=code)
    for i, code in enumerate(("101", "333", "512")):
        resistor(0.40 + i * 0.07, 0.80, 0.055, code=code)
    capacitor(0.285, 0.60, 0.075)
    capacitor(0.285, 0.82, 0.06, (40, 44, 90))
    capacitor(0.90, 0.36, 0.065, (70, 50, 40))

    # silkscreen labels
    silk = load_font("mono-medium", int(24 * s))
    for text, (tx, ty) in {
        "U1": (0.365, 0.265),
        "U2": (0.085, 0.085),
        "U7": (0.725, 0.52),
        "C12": (0.27, 0.50),
        "R4": (0.165, 0.50),
        "J1": (0.90, 0.90),
    }.items():
        d.text((tx * w, ty * h), text, font=silk, fill=(226, 236, 226, 210), anchor="lm")
    # crystal oscillator
    xb = (0.44 * w, 0.10 * h, 0.58 * w, 0.19 * h)
    shadow_rect(xb, 6, 130)
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle(xb, radius=14 * s, fill=(186, 188, 192), outline=(120, 122, 126), width=int(2 * s))
    fc = load_font("mono", int(22 * s))
    d.text(((xb[0] + xb[2]) / 2, (xb[1] + xb[3]) / 2), "25.000", font=fc, fill=(70, 72, 76), anchor="mm")

    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    arr *= vignette(w, h, 0.5)[..., None]
    arr += fine_grain(w, h, 7)[..., None] * 2.0
    return to_image(arr).resize((width, height), Image.Resampling.LANCZOS)


def manuscript_map(width: int = 1920, height: int = 1080) -> Image.Image:
    """Aged cartographic manuscript: parchment, inked coastline, rhumb lines, compass rose."""
    w, h = width * SS, height * SS
    s = h / 1080.0
    rng = np.random.default_rng(44)

    paper = np.zeros((h, w, 3), dtype=np.float32)
    paper[:] = (222, 204, 164)
    n = noise(w, h, 51, octaves=5)
    fibres = noise(w, h, 52, octaves=2)
    paper[..., 0] += (n - 0.5) * 34 + (fibres - 0.5) * 10
    paper[..., 1] += (n - 0.5) * 32 + (fibres - 0.5) * 9
    paper[..., 2] += (n - 0.5) * 26 + (fibres - 0.5) * 6
    # foxing spots
    for _ in range(40):
        fx, fy = rng.random() * w, rng.random() * h
        fr = rng.uniform(4, 22) * s
        ys, xs = np.ogrid[0:h, 0:w]
        m = np.exp(-((xs - fx) ** 2 + (ys - fy) ** 2) / (2 * fr * fr)) * rng.uniform(0.05, 0.16)
        paper[..., 2] -= m * 90
        paper[..., 1] -= m * 50
        paper[..., 0] -= m * 20
    img = to_image(paper).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")

    ink = (58, 40, 26, 230)
    faint = (92, 66, 40, 120)

    # graticule
    for i in range(1, 12):
        x = w * i / 12
        d.line((x, 0, x, h), fill=(110, 84, 52, 50), width=max(1, int(1.2 * s)))
    for i in range(1, 8):
        y = h * i / 8
        d.line((0, y, w, y), fill=(110, 84, 52, 50), width=max(1, int(1.2 * s)))

    # rhumb lines radiating from two nodes
    for nx, ny in ((0.22, 0.70), (0.78, 0.30)):
        for k in range(32):
            a = 2 * math.pi * k / 32
            L = w * 1.5
            col = (150, 60, 40, 70) if k % 4 == 0 else (60, 90, 80, 55)
            d.line(
                (nx * w, ny * h, nx * w + L * math.cos(a), ny * h + L * math.sin(a)),
                fill=col,
                width=max(1, int(1.3 * s)),
            )

    def coast(points, fill, outline):
        pts = [(x * w, y * h) for x, y in points]
        d.polygon(pts, fill=fill)
        d.line(pts + [pts[0]], fill=outline, width=int(3.2 * s), joint="curve")
        # coastal hatching just offshore
        cxp = sum(p[0] for p in pts) / len(pts)
        cyp = sum(p[1] for p in pts) / len(pts)
        for k in (1.025, 1.05, 1.075):
            hp = [(cxp + (x - cxp) * k, cyp + (y - cyp) * k) for x, y in pts]
            d.line(hp + [hp[0]], fill=(70, 60, 44, int(110 / k)), width=max(1, int(1.4 * s)), joint="curve")

    land = (196, 170, 118, 255)
    coast(
        [
            (-0.05, -0.05),
            (0.46, -0.05),
            (0.44, 0.10),
            (0.38, 0.16),
            (0.40, 0.26),
            (0.33, 0.33),
            (0.35, 0.42),
            (0.27, 0.50),
            (0.24, 0.62),
            (0.15, 0.66),
            (0.10, 0.78),
            (-0.05, 0.84),
        ],
        land,
        ink,
    )
    coast(
        [
            (0.70, 1.05),
            (0.66, 0.86),
            (0.72, 0.76),
            (0.70, 0.64),
            (0.78, 0.56),
            (0.86, 0.58),
            (0.90, 0.48),
            (1.05, 0.44),
            (1.05, 1.05),
        ],
        land,
        ink,
    )
    coast(
        [(0.52, 0.40), (0.58, 0.36), (0.63, 0.40), (0.61, 0.47), (0.55, 0.48)],
        land,
        ink,
    )
    coast(
        [(0.47, 0.70), (0.52, 0.66), (0.56, 0.71), (0.52, 0.76)],
        land,
        ink,
    )

    # mountain glyphs
    def mountain(mx, my, size):
        mx, my, size = mx * w, my * h, size * h
        d.polygon([(mx - size, my), (mx - size * 0.2, my - size * 1.1), (mx + size * 0.5, my)], fill=(120, 92, 56, 200))
        d.polygon(
            [(mx - size * 0.1, my), (mx + size * 0.5, my - size * 0.9), (mx + size * 1.1, my)], fill=(140, 108, 66, 200)
        )

    for mx, my, ms in (
        (0.12, 0.30, 0.035),
        (0.18, 0.36, 0.03),
        (0.08, 0.44, 0.032),
        (0.20, 0.22, 0.028),
        (0.80, 0.78, 0.034),
        (0.88, 0.70, 0.03),
        (0.76, 0.88, 0.028),
    ):
        mountain(mx, my, ms)

    # trees
    def tree(tx, ty, size):
        tx, ty, size = tx * w, ty * h, size * h
        d.line((tx, ty, tx, ty - size * 0.5), fill=ink, width=int(2 * s))
        d.ellipse((tx - size * 0.35, ty - size * 1.3, tx + size * 0.35, ty - size * 0.4), fill=(78, 100, 60, 210))

    for tx, ty in ((0.27, 0.14), (0.30, 0.20), (0.06, 0.60), (0.14, 0.56), (0.92, 0.62)):
        tree(tx, ty, 0.035)

    # sea waves
    for _ in range(70):
        wx, wy = rng.random() * w, rng.random() * h
        # only draw in open water roughly
        if (wx / w < 0.42 and wy / h < 0.8 and wx / w < 0.45 - wy / h * 0.3) or (wx / w > 0.66 and wy / h > 0.5):
            continue
        L = rng.uniform(14, 30) * s
        d.arc((wx, wy, wx + L, wy + L * 0.35), 200, 340, fill=(50, 80, 100, 120), width=max(1, int(1.6 * s)))

    # compass rose
    rx, ry, rr = 0.56 * w, 0.30 * h, 0.13 * h
    d.ellipse((rx - rr * 1.25, ry - rr * 1.25, rx + rr * 1.25, ry + rr * 1.25), outline=faint, width=int(2 * s))
    for k in range(8):
        a = 2 * math.pi * k / 8 - math.pi / 2
        tip = (rx + rr * math.cos(a), ry + rr * math.sin(a))
        left = (rx + rr * 0.22 * math.cos(a + math.pi / 2), ry + rr * 0.22 * math.sin(a + math.pi / 2))
        right = (rx + rr * 0.22 * math.cos(a - math.pi / 2), ry + rr * 0.22 * math.sin(a - math.pi / 2))
        long = 1.0 if k % 2 == 0 else 0.7
        tip = (rx + rr * long * math.cos(a), ry + rr * long * math.sin(a))
        d.polygon([tip, left, (rx, ry)], fill=(40, 30, 22, 235))
        d.polygon([tip, right, (rx, ry)], fill=(236, 226, 200, 235), outline=ink)
    d.ellipse((rx - rr * 0.1, ry - rr * 0.1, rx + rr * 0.1, ry + rr * 0.1), fill=(150, 40, 30, 255))
    nf = load_font("serif-bold", int(40 * s))
    d.text((rx, ry - rr * 1.25 - 8 * s), "N", font=nf, fill=ink, anchor="mb")

    # lettering
    title = load_font("serif-bold", int(74 * s))
    d.text((0.50 * w, 0.075 * h), "MARE INTERNUM", font=title, fill=(52, 34, 22, 235), anchor="mm")
    sub = load_font("serif-italic", int(38 * s))
    d.text(
        (0.50 * w, 0.135 * h),
        "drawn from the survey of the western pilots",
        font=sub,
        fill=(80, 56, 36, 210),
        anchor="mm",
    )
    lab = load_font("serif-italic", int(40 * s))
    d.text((0.15 * w, 0.47 * h), "Terra Occidens", font=lab, fill=(60, 40, 26, 220), anchor="mm")
    d.text((0.85 * w, 0.80 * h), "Ora Australis", font=lab, fill=(60, 40, 26, 220), anchor="mm")
    small = load_font("serif", int(30 * s))
    d.text((0.575 * w, 0.435 * h), "Ins. Alba", font=small, fill=(60, 40, 26, 220), anchor="lm")

    # neatline border
    m = 22 * s
    d.rectangle((m, m, w - m, h - m), outline=(60, 40, 26, 220), width=int(4 * s))
    d.rectangle((m + 9 * s, m + 9 * s, w - m - 9 * s, h - m - 9 * s), outline=(60, 40, 26, 160), width=int(1.6 * s))

    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    # edge darkening like aged sheets
    arr *= vignette(w, h, 0.42)[..., None]
    arr += fine_grain(w, h, 9)[..., None] * 2.4
    return to_image(arr).resize((width, height), Image.Resampling.LANCZOS)


def street_scene(width: int = 1920, height: int = 1080) -> Image.Image:
    """Dusk city street with lit windows, a parked car, and a pedestrian (privacy/redaction demo)."""
    w, h = width * SS, height * SS
    s = h / 1080.0
    rng = np.random.default_rng(77)

    sky = np.zeros((h, w, 3), dtype=np.float32)
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    top = np.array([26, 34, 66], dtype=np.float32)
    horizon = np.array([196, 120, 86], dtype=np.float32)
    sky[:] = top * (1 - t[..., None]) + horizon * t[..., None]
    img = to_image(sky).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")

    # buildings
    x = -20 * s
    palette = [(70, 62, 66), (86, 70, 66), (60, 60, 72), (96, 78, 70), (54, 56, 64)]
    idx = 0
    while x < w:
        bw = rng.uniform(150, 300) * s
        bh = rng.uniform(0.45, 0.78) * h
        col = palette[idx % len(palette)]
        idx += 1
        top_y = h * 0.80 - bh
        d.rectangle((x, top_y, x + bw, h * 0.82), fill=col)
        d.rectangle((x, top_y, x + bw, top_y + 8 * s), fill=tuple(min(255, c + 24) for c in col))
        cols = int(bw // (46 * s))
        rows = int(bh // (60 * s))
        for r in range(rows):
            for c in range(cols):
                wx = x + 18 * s + c * 46 * s
                wy = top_y + 26 * s + r * 60 * s
                lit = rng.random() < 0.55
                fill = (250, 206, 120, 235) if lit else (30, 34, 48, 230)
                d.rectangle((wx, wy, wx + 24 * s, wy + 36 * s), fill=fill)
                if lit:
                    d.rectangle((wx + 11 * s, wy, wx + 13 * s, wy + 36 * s), fill=(120, 90, 50, 200))
        # shopfront
        d.rectangle((x + 10 * s, h * 0.70, x + bw - 10 * s, h * 0.81), fill=(34, 30, 34))
        if rng.random() < 0.7:
            d.rectangle((x + 16 * s, h * 0.715, x + bw - 16 * s, h * 0.80), fill=(232, 170, 96, 200))
        x += bw + rng.uniform(2, 10) * s

    # road and pavement
    d.rectangle((0, h * 0.80, w, h * 0.835), fill=(92, 86, 84))
    d.rectangle((0, h * 0.835, w, h), fill=(44, 44, 50))
    for i in range(9):
        lx = i * w / 8 - 20 * s
        d.rectangle((lx, h * 0.915, lx + w * 0.06, h * 0.93), fill=(210, 200, 170, 170))

    # street lamp glow
    for lx in (0.30, 0.66):
        cx0 = lx * w
        d.rectangle((cx0 - 4 * s, h * 0.30, cx0 + 4 * s, h * 0.81), fill=(30, 30, 34))
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((cx0 - 70 * s, h * 0.27, cx0 + 70 * s, h * 0.36), fill=(255, 214, 140, 150))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(26 * s)))
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse((cx0 - 14 * s, h * 0.285, cx0 + 14 * s, h * 0.325), fill=(255, 236, 190))

    # car
    cx0, cy0 = 0.70 * w, 0.875 * h
    cw, ch = 0.30 * w, 0.13 * h
    d.ellipse((cx0 - cw * 0.52, cy0 + ch * 0.30, cx0 + cw * 0.52, cy0 + ch * 0.55), fill=(0, 0, 0, 120))
    d.rounded_rectangle(
        (cx0 - cw / 2, cy0 - ch * 0.15, cx0 + cw / 2, cy0 + ch * 0.38), radius=22 * s, fill=(122, 26, 30)
    )
    d.polygon(
        [
            (cx0 - cw * 0.30, cy0 - ch * 0.12),
            (cx0 - cw * 0.20, cy0 - ch * 0.55),
            (cx0 + cw * 0.18, cy0 - ch * 0.55),
            (cx0 + cw * 0.32, cy0 - ch * 0.12),
        ],
        fill=(128, 30, 34),
    )
    d.polygon(
        [
            (cx0 - cw * 0.27, cy0 - ch * 0.14),
            (cx0 - cw * 0.18, cy0 - ch * 0.50),
            (cx0 - cw * 0.02, cy0 - ch * 0.50),
            (cx0 - cw * 0.02, cy0 - ch * 0.14),
        ],
        fill=(70, 92, 120),
    )
    d.polygon(
        [
            (cx0 + cw * 0.01, cy0 - ch * 0.50),
            (cx0 + cw * 0.16, cy0 - ch * 0.50),
            (cx0 + cw * 0.28, cy0 - ch * 0.14),
            (cx0 + cw * 0.01, cy0 - ch * 0.14),
        ],
        fill=(70, 92, 120),
    )
    for wx in (cx0 - cw * 0.32, cx0 + cw * 0.32):
        wr = ch * 0.26
        wy = cy0 + ch * 0.36
        d.ellipse((wx - wr, wy - wr, wx + wr, wy + wr), fill=(18, 18, 20))
        d.ellipse((wx - wr * 0.55, wy - wr * 0.55, wx + wr * 0.55, wy + wr * 0.55), fill=(150, 150, 154))
    # headlight & plate
    d.rounded_rectangle(
        (cx0 - cw * 0.50, cy0 + ch * 0.0, cx0 - cw * 0.44, cy0 + ch * 0.12), radius=4 * s, fill=(255, 240, 200)
    )
    d.rounded_rectangle(
        (cx0 - cw * 0.47, cy0 + ch * 0.16, cx0 - cw * 0.30, cy0 + ch * 0.30), radius=3 * s, fill=(236, 232, 214)
    )
    pf = load_font("mono-bold", int(ch * 0.10))
    d.text((cx0 - cw * 0.385, cy0 + ch * 0.23), "K 4821", font=pf, fill=(30, 30, 40), anchor="mm")

    # pedestrian
    px, py = 0.20 * w, 0.83 * h
    ph = 0.36 * h
    d.ellipse((px - ph * 0.16, py - 4 * s, px + ph * 0.20, py + 10 * s), fill=(0, 0, 0, 110))
    skin = (214, 170, 136)
    d.rounded_rectangle(
        (px - ph * 0.13, py - ph * 0.80, px + ph * 0.13, py - ph * 0.42), radius=ph * 0.06, fill=(46, 62, 96)
    )
    d.line((px - ph * 0.06, py - ph * 0.44, px - ph * 0.08, py), fill=(40, 40, 48), width=int(ph * 0.09))
    d.line((px + ph * 0.06, py - ph * 0.44, px + ph * 0.09, py), fill=(40, 40, 48), width=int(ph * 0.09))
    d.line((px - ph * 0.13, py - ph * 0.76, px - ph * 0.19, py - ph * 0.46), fill=(46, 62, 96), width=int(ph * 0.07))
    d.line((px + ph * 0.13, py - ph * 0.76, px + ph * 0.18, py - ph * 0.47), fill=(46, 62, 96), width=int(ph * 0.07))
    d.ellipse((px - ph * 0.085, py - ph * 0.98, px + ph * 0.085, py - ph * 0.80), fill=skin)
    d.pieslice((px - ph * 0.09, py - ph * 1.0, px + ph * 0.09, py - ph * 0.84), 180, 360, fill=(52, 36, 28))
    # face features
    er = ph * 0.012
    for ex in (px - ph * 0.035, px + ph * 0.035):
        d.ellipse((ex - er, py - ph * 0.90 - er, ex + er, py - ph * 0.90 + er), fill=(40, 30, 26))
    d.arc(
        (px - ph * 0.04, py - ph * 0.88, px + ph * 0.04, py - ph * 0.835),
        20,
        160,
        fill=(120, 60, 50),
        width=int(2.5 * s),
    )

    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    arr *= vignette(w, h, 0.45)[..., None]
    arr += fine_grain(w, h, 13)[..., None] * 2.6
    return to_image(arr).resize((width, height), Image.Resampling.LANCZOS)
