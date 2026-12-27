"""Test suite for callouts."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from callouts import cli
from callouts.color import luminance, mix, parse_color, to_hex, with_alpha
from callouts.easing import clamp, ease_in_out_cubic, ease_out_back, ease_out_cubic, pulse, span
from callouts.export import ExportError, export, format_for
from callouts.geometry import (
    curved_arrow_points,
    external_tangents,
    polyline_length,
    polyline_prefix,
    rounded_corner_polyline,
)
from callouts.presets import list_project_presets, preset_project
from callouts.project import CALLOUT_TYPES, ProjectError, load_project, project_from_dict
from callouts.render import checkerboard, iter_frame_times, render_frame
from callouts.samples import generate_sample, list_samples
from callouts.themes import THEMES, get_theme
from callouts.version import __version__

HAS_FFMPEG = shutil.which("ffmpeg") is not None
SMALL = (320, 180)


def project_with(*callouts, **extra):
    data = {
        "width": 640,
        "height": 360,
        "duration": 2.0,
        "fps": 10,
        "background": "sample:watch",
        "callouts": list(callouts),
    }
    data.update(extra)
    return project_from_dict(data)


# ----------------------------------------------------------------- version / themes


def test_version():
    assert __version__ == "1.0.0"


def test_four_themes_exist():
    for name in ("editorial-vox", "forensic-hud", "museum-ink", "minimal-white"):
        assert name in THEMES
        assert get_theme(name).name == name


def test_unknown_theme_raises():
    with pytest.raises(ValueError):
        get_theme("nope")


# ----------------------------------------------------------------- easing / geometry / colour


def test_easing_endpoints_and_clamp():
    for fn in (ease_out_cubic, ease_in_out_cubic):
        assert fn(0.0) == pytest.approx(0.0)
        assert fn(1.0) == pytest.approx(1.0)
    assert ease_out_back(1.0) == pytest.approx(1.0)
    assert clamp(2.0) == 1.0 and clamp(-1.0) == 0.0
    assert span(0.5, 0.25, 0.75) == pytest.approx(0.5)
    assert 0.0 <= pulse(0.3) <= 1.0


def test_polyline_prefix_length():
    pts = [(0, 0), (10, 0), (10, 10)]
    assert polyline_length(pts) == pytest.approx(20)
    half = polyline_prefix(pts, 0.5)
    assert polyline_length(half) == pytest.approx(10)
    assert polyline_prefix(pts, 0.0)[0] == (0, 0)
    assert polyline_prefix(pts, 1.0)[-1] == (10, 10)


def test_rounded_corners_keep_endpoints():
    pts = rounded_corner_polyline([(0, 0), (50, 0), (50, 50)], 10)
    assert pts[0] == (0, 0)
    assert pts[-1] == (50, 50)
    assert len(pts) > 3


def test_curved_arrow_and_tangents():
    pts, _ = curved_arrow_points((0, 0), (100, 50), 0.3)
    assert pts[0] == pytest.approx((0, 0))
    assert pts[-1] == pytest.approx((100, 50))
    tans = external_tangents((0, 0), 10, (100, 0), 20)
    assert len(tans) == 2


def test_colours():
    assert parse_color("#ff8000") == (255, 128, 0)
    assert parse_color("#fff") == (255, 255, 255)
    assert with_alpha((1, 2, 3), 0.5)[3] == 128
    assert mix((0, 0, 0), (255, 255, 255), 0.5)[0] in (127, 128)
    assert luminance((255, 255, 255)) > luminance((0, 0, 0))
    assert to_hex((255, 128, 0)).lower() == "#ff8000"


# ----------------------------------------------------------------- project parsing


def test_parse_all_types():
    p = project_with(
        {"type": "leader", "anchor": [0.2, 0.2]},
        {"type": "loupe", "target": [0.3, 0.3]},
        {"type": "ring", "target": [0.4, 0.4]},
        {"type": "box", "rect": [0.1, 0.1, 0.2, 0.2]},
        {"type": "redact", "rect": [0.5, 0.5, 0.1, 0.1]},
        {"type": "arrow", "from": [0.1, 0.8], "to": [0.3, 0.6]},
    )
    assert tuple(c.type for c in p.callouts) == CALLOUT_TYPES


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "unknown"},
        {"type": "leader"},
        {"type": "leader", "anchor": [0.1]},
        {"type": "box", "rect": [0, 0, 1]},
        {"type": "ring", "target": [0.5, 0.5], "style": "weird"},
        {"type": "arrow", "from": [0, 0], "to": [1, 1], "colour": "red"},
        {"type": "leader", "anchor": [0.1, 0.1], "start": 1.0, "end": 0.5},
    ],
)
def test_invalid_callouts_rejected(bad):
    with pytest.raises(ProjectError):
        project_with(bad)


def test_roundtrip_to_dict():
    p = preset_project("watch")
    again = project_from_dict(p.to_dict())
    assert again.to_dict() == p.to_dict()


def test_load_json_and_yaml(tmp_path: Path):
    p = preset_project("map")
    j = tmp_path / "p.json"
    j.write_text(json.dumps(p.to_dict()), encoding="utf-8")
    assert load_project(j).theme == "museum-ink"
    y = tmp_path / "p.yaml"
    y.write_text("theme: forensic-hud\ncallouts:\n  - type: ring\n    target: [0.5, 0.5]\n", encoding="utf-8")
    loaded = load_project(y)
    assert loaded.theme == "forensic-hud" and loaded.callouts[0].type == "ring"


def test_presets_and_samples():
    assert set(list_project_presets()) == {"watch", "circuit", "map", "street"}
    assert set(list_samples()) == {"watch", "circuit", "map", "street"}
    for name in list_project_presets():
        assert preset_project(name).callouts
    img = generate_sample("circuit", 320, 180)
    assert img.size == (320, 180)
    assert generate_sample("circuit", 320, 180).tobytes() == img.tobytes()


# ----------------------------------------------------------------- rendering


@pytest.mark.parametrize(
    "callout",
    [
        {"type": "leader", "anchor": [0.5, 0.5], "label": [0.2, 0.2], "title": "A", "detail": "b"},
        {"type": "loupe", "target": [0.5, 0.5], "loupe": [0.8, 0.3]},
        {"type": "loupe", "target": [0.5, 0.5], "loupe": [0.8, 0.7], "shape": "rect"},
        {"type": "ring", "target": [0.5, 0.5]},
        {"type": "ring", "target": [0.5, 0.5], "style": "reticle"},
        {"type": "box", "rect": [0.3, 0.3, 0.3, 0.3], "title": "Box"},
        {"type": "box", "rect": [0.3, 0.3, 0.3, 0.3], "style": "solid", "dim": True},
        {"type": "redact", "rect": [0.3, 0.3, 0.2, 0.1]},
        {"type": "redact", "rect": [0.3, 0.3, 0.2, 0.1], "mode": "pixelate"},
        {"type": "redact", "rect": [0.3, 0.3, 0.2, 0.1], "mode": "blur"},
        {"type": "arrow", "from": [0.2, 0.8], "to": [0.6, 0.5]},
    ],
)
def test_each_primitive_changes_frame(callout):
    p = project_with(callout)
    plain = project_with()
    a = render_frame(p, 1.8, SMALL, supersample=1)
    b = render_frame(plain, 1.8, SMALL, supersample=1)
    assert a.size == SMALL
    assert a.tobytes() != b.tobytes()


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_renders(theme):
    p = replace(preset_project("watch"), theme=theme)
    frame = render_frame(p, 4.5, SMALL, supersample=1)
    assert frame.mode == "RGBA" and frame.size == SMALL


def test_animation_progresses():
    p = project_with({"type": "leader", "anchor": [0.5, 0.5], "label": [0.2, 0.2], "title": "A", "start": 0.0})
    early = render_frame(p, 0.05, SMALL, supersample=1)
    late = render_frame(p, 1.9, SMALL, supersample=1)
    assert early.tobytes() != late.tobytes()


def test_before_start_is_hidden():
    p = project_with({"type": "ring", "target": [0.5, 0.5], "start": 1.0})
    plain = project_with()
    assert (
        render_frame(p, 0.5, SMALL, supersample=1).tobytes() == render_frame(plain, 0.5, SMALL, supersample=1).tobytes()
    )


def test_transparent_render_has_alpha():
    p = project_with({"type": "ring", "target": [0.5, 0.5]})
    frame = render_frame(p, 1.8, SMALL, background="transparent", transparent=True, supersample=1)
    lo, hi = frame.getchannel("A").getextrema()
    assert lo == 0 and hi > 0


def test_frame_times():
    p = project_with(duration=2.0, fps=10)
    times = iter_frame_times(p)
    assert len(times) == 20 and times[0] == 0.0


def test_checkerboard():
    assert checkerboard((64, 32)).size == (64, 32)


# ----------------------------------------------------------------- export


def test_format_for():
    assert format_for("a.png") == "png"
    assert format_for("a.gif") == "gif"
    assert format_for("a.webm") == "webm"
    assert format_for("a.mp4") == "mp4"
    assert format_for("a.bin", "gif") == "gif"
    with pytest.raises(ExportError):
        format_for("a.xyz")


def test_export_png(tmp_path: Path):
    out = export(preset_project("map"), tmp_path / "o.png", size=SMALL, supersample=1)
    with Image.open(out) as image:
        assert image.size == SMALL


def test_export_transparent_png_bakes_pixelation(tmp_path: Path):
    out = export(preset_project("street"), tmp_path / "t.png", size=SMALL, supersample=1, transparent=True)
    im = Image.open(out).convert("RGBA")
    assert im.getchannel("A").getextrema()[0] == 0
    # pixelated face region is opaque in the overlay
    x, y = int(0.20 * SMALL[0]), int(0.50 * SMALL[1])
    assert im.getpixel((x, y))[3] > 200


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_export_gif(tmp_path: Path):
    p = replace(preset_project("watch"), duration=0.6, fps=5)
    out = export(p, tmp_path / "o.gif", size=(160, 90), supersample=1)
    with Image.open(out) as gif:
        assert getattr(gif, "n_frames", 1) >= 2


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_export_webm_alpha(tmp_path: Path):
    p = replace(preset_project("map"), duration=0.6, fps=5)
    out = export(p, tmp_path / "o.webm", size=(160, 90), supersample=1)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name:stream_tags=alpha_mode",
            "-of",
            "csv=p=0",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "vp9" in probe and "1" in probe
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(out),
            "-vf",
            "alphaextract",
            "-frames:v",
            "3",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    assert min(raw) == 0 and max(raw) > 0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_export_mp4_over_video(tmp_path: Path):
    src = tmp_path / "bg.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=160x90:rate=5:duration=1",
            "-pix_fmt",
            "yuv420p",
            str(src),
        ],
        check=True,
    )
    p = replace(preset_project("watch"), duration=0.6, fps=5)
    out = export(p, tmp_path / "o.mp4", size=(160, 90), supersample=1, background=str(src))
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(out)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "h264" in probe


# ----------------------------------------------------------------- CLI


def test_cli_themes_presets(capsys):
    assert cli.main(["themes"]) == 0
    assert "museum-ink" in capsys.readouterr().out
    assert cli.main(["presets"]) == 0
    assert "street" in capsys.readouterr().out


def test_cli_init_validate_render(tmp_path: Path, capsys):
    pj = tmp_path / "p.json"
    assert cli.main(["init", "circuit", "-o", str(pj)]) == 0
    assert cli.main(["validate", str(pj)]) == 0
    out = tmp_path / "o.png"
    assert cli.main(["render", str(pj), "-o", str(out), "--size", "320x180", "--supersample", "1"]) == 0
    assert out.exists()
    assert cli.main(["render", "watch", "-o", str(tmp_path / "t.png"), "--transparent", "--size", "160x90"]) == 0
    with Image.open(tmp_path / "t.png") as image:
        assert image.getchannel("A").getextrema()[0] == 0


def test_cli_errors(tmp_path: Path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"callouts": [{"type": "nope"}]}', encoding="utf-8")
    assert cli.main(["validate", str(bad)]) == 2
    assert "error" in capsys.readouterr().err
    assert cli.main([]) == 1


def test_cli_sample(tmp_path: Path):
    out = tmp_path / "s.png"
    assert cli.main(["sample", "street", "-o", str(out), "--size", "160x90"]) == 0
    with Image.open(out) as image:
        assert image.size == (160, 90)


# ----------------------------------------------------------------- studio


@pytest.fixture()
def studio_url():
    from callouts.studio.server import make_server

    server = make_server("127.0.0.1", 0, preset="map")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _post(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req)


def test_studio_index_and_state(studio_url):
    html = urllib.request.urlopen(studio_url + "/").read().decode()
    assert "callouts" in html and "studio" in html
    state = json.loads(urllib.request.urlopen(studio_url + "/api/state").read())
    assert state["preset"] == "map"
    assert len(state["themes"]) >= 4
    preset = json.loads(urllib.request.urlopen(studio_url + "/api/preset/street").read())
    assert preset["theme"] == "minimal-white"


def test_studio_preview_and_export(studio_url):
    project = preset_project("watch").to_dict()
    res = _post(studio_url + "/api/preview", {"project": project, "time": 3.0, "width": 320})
    assert res.headers["Content-Type"] == "image/png"
    assert res.read(8) == b"\x89PNG\r\n\x1a\n"
    res = _post(studio_url + "/api/export", {"project": project, "format": "png", "transparent": True})
    assert res.read(8) == b"\x89PNG\r\n\x1a\n"


def test_studio_rejects_invalid(studio_url):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _post(studio_url + "/api/preview", {"project": {"callouts": [{"type": "nope"}]}})
    with exc.value as response:
        assert response.code == 400
    with pytest.raises(urllib.error.HTTPError) as failure:
        urllib.request.urlopen(studio_url + "/missing")
    failure.value.close()
