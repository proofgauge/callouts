"""End-to-end checks for timed filters on otherwise empty RGBA exports."""

from __future__ import annotations

import gc
import io
import json
import shutil
import subprocess
import threading
import urllib.request
import weakref
from dataclasses import replace

import pytest
from PIL import Image, ImageChops

from callouts import cli
from callouts import export as writer
from callouts.project import ProjectError, load_project, project_from_dict
from callouts.render import render_frame
from callouts.studio import server
from callouts.video import VideoError

SIZE = (256, 144)
CLEAR = (0, 0, 0, 0)


def recipe(mode="pixelate", **edits):
    effect = {
        "type": "redact",
        "mode": mode,
        "start": 1,
        "end": 3,
        "intro": 1,
        "outro": 1,
        "rect": [0.25, 0.25, 0.5, 0.5],
        **edits,
    }
    return {
        "width": SIZE[0],
        "height": SIZE[1],
        "fps": 2,
        "duration": 4,
        "background": "color:#2e5f95",
        "callouts": [effect],
    }


def check_bounds(image, width):
    expected = Image.new("RGBA", SIZE, CLEAR)
    if width:
        expected.paste((46, 95, 149, 255), (64, 36, 64 + width, 108))
    # Compare all four channels. An alpha-only bounding box hides stale RGB.
    assert image.mode == "RGBA"
    assert image.tobytes() == expected.tobytes()


@pytest.mark.parametrize("mode", ["blur", "pixelate"])
@pytest.mark.parametrize("supersample", [1, 2, 3])
def test_png_preview_and_movie_frames_share_exact_coverage(tmp_path, mode, supersample):
    project = project_from_dict(recipe(mode))
    frames = writer.iter_composited_frames(project, SIZE, transparent=True, supersample=supersample)
    for i, (movie, width) in enumerate(zip(frames, [0, 0, 0, 64, 128, 64, 0, 0], strict=True)):
        check_bounds(movie, width)
        check_bounds(render_frame(project, i / 2, transparent=True, supersample=supersample), width)
        out = writer.export_png(project, tmp_path / "alpha.png", time=i / 2, transparent=True, supersample=supersample)
        with Image.open(out) as image:
            check_bounds(image, width)


@pytest.mark.parametrize("mode", ["blur", "pixelate"])
def test_only_the_filtered_pixels_are_copied_from_a_pattern(tmp_path, mode):
    project = project_from_dict(recipe(mode))
    path = tmp_path / "grid.png"
    grid = Image.new("RGB", SIZE, "blue")
    for x in range(0, SIZE[0], 4):
        grid.paste((255, 0, 0), (x, 0, x + 2, SIZE[1]))
    grid.save(path)
    solid = render_frame(project, 1.5, background=path, supersample=1)
    overlay = render_frame(project, 1.5, background=path, transparent=True, supersample=1)
    region = (64, 36, 128, 108)
    assert ImageChops.difference(grid.crop(region), solid.convert("RGB").crop(region)).getbbox()
    expected = Image.new("RGBA", SIZE, CLEAR)
    expected.paste(solid.crop(region), region)
    assert overlay.tobytes() == expected.tobytes()
    assert Image.alpha_composite(grid.convert("RGBA"), overlay).tobytes() == solid.tobytes()


def test_retracting_pixel_effect_and_pixel_units_survive_json_round_trip():
    data = recipe("blur", rect=[64, 36, 128, 72], reveal=True, outro=0)
    data["units"] = "px"
    project = project_from_dict(json.loads(json.dumps(project_from_dict(data).to_dict())))
    assert (project.callouts[0].intro, project.callouts[0].outro) == (1, 0)
    for t, width in [(0, 0), (1, 128), (1.5, 64), (2, 0)]:
        check_bounds(render_frame(project, t, transparent=True), width)


def test_multiple_filters_do_not_restore_inactive_areas():
    data = recipe("blur", start=0, end=1, intro=0, outro=0, rect=[0, 0, 0.5, 0.5])
    data["callouts"].append(recipe("pixelate", rect=[0.75, 0.5, 0.5, 0.5], intro=0)["callouts"][0])
    frame = render_frame(project_from_dict(data), 1.75, transparent=True)
    assert frame.getchannel("A").getbbox() == (192, 72, 256, 144)
    assert frame.getpixel((50, 20)) == CLEAR


def test_cli_keeps_the_project_reference_for_transparent_png(tmp_path):
    src, dest = tmp_path / "input.json", tmp_path / "output.png"
    src.write_text(json.dumps(recipe()), encoding="utf-8")
    assert cli.main(["render", str(src), "--time", "1.5", "--transparent", "-o", str(dest)]) == 0
    with Image.open(dest) as im:
        check_bounds(im, 64)


def test_missing_filter_reference_leaves_approved_output_intact(tmp_path):
    dest = tmp_path / "out.png"
    dest.write_bytes(b"approved")
    project = replace(project_from_dict(recipe()), background=None)
    with pytest.raises(writer.ExportError, match="background"):
        writer.export(project, dest, time=2, transparent=True)
    assert dest.read_bytes() == b"approved"


@pytest.mark.parametrize(
    "edits",
    [
        {"start": float("nan")},
        {"end": float("inf")},
        {"intro": float("nan")},
        {"outro": float("inf")},
        {"strength": 10**400},
        {"rect": [0, 0, float("nan"), 0.25]},
    ],
)
def test_invalid_effect_inputs_are_rejected(edits):
    with pytest.raises(ProjectError, match="finite"):
        project_from_dict(recipe(**edits))


@pytest.mark.parametrize("time", [float("inf"), float("nan"), -0.01])
def test_invalid_still_time_keeps_old_file(tmp_path, time):
    path = tmp_path / "existing.png"
    path.write_bytes(b"previous")
    with pytest.raises(writer.ExportError, match="time"):
        writer.export(project_from_dict(recipe()), path, time=time, transparent=True)
    assert path.read_bytes() == b"previous"


@pytest.mark.parametrize("transparent", [True, False])
def test_video_still_releases_prior_frames(monkeypatch, tmp_path, transparent):
    refs = []

    def video(path, size, fps, count):
        assert count == 241
        for i in range(count):
            frame = Image.new("RGBA", size, (i, 40, 60, 255))
            refs.append(weakref.ref(frame))
            if i == 200:
                gc.collect()
                assert sum(ref() is not None for ref in refs) <= 3
            yield frame

    monkeypatch.setattr(writer, "iter_video_frames", video)
    raw = recipe(start=0, end=4, intro=0)
    raw["fps"] = 120
    out = writer.export_png(
        project_from_dict(raw), tmp_path / "still.png", background="clip.mp4", time=2, transparent=transparent
    )
    with Image.open(out) as im:
        assert im.getpixel((100, 70)) == (240, 40, 60, 255)
        assert im.getpixel((5, 5)) == (CLEAR if transparent else (240, 40, 60, 255))


def test_late_error_from_video_still_leaves_approved_file(monkeypatch, tmp_path):
    def video(path, size, fps, count):
        yield Image.new("RGBA", size)
        raise VideoError("late decode error")

    monkeypatch.setattr(writer, "iter_video_frames", video)
    path = tmp_path / "approved.png"
    path.write_bytes(b"ok")
    with pytest.raises(writer.ExportError, match="late decode"):
        writer.export(project_from_dict(recipe()), path, time=0, background="clip.mp4", transparent=True)
    assert path.read_bytes() == b"ok"


def test_webm_decoded_alpha_matches_timing(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or "libvpx-vp9" not in subprocess.check_output([ffmpeg, "-hide_banner", "-encoders"], text=True):
        pytest.skip("Needs FFmpeg with libvpx VP9")
    dest = writer.export(project_from_dict(recipe()), tmp_path / "timed.webm")
    pixels = subprocess.check_output(
        [
            ffmpeg,
            "-v",
            "error",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(dest),
            "-vf",
            "alphaextract",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=40,
    )
    size = SIZE[0] * SIZE[1]
    assert len(pixels) == 8 * size
    expected = [0, 0, 0, 64, 128, 64, 0, 0]
    for i, width in enumerate(expected):
        alpha = pixels[i * size : (i + 1) * size]
        assert sum(x > 127 for x in alpha) == width * 72


@pytest.mark.parametrize("nested", [True, False])
def test_uploaded_reference_used_for_studio_preview_and_export(nested):
    app = server.make_server("127.0.0.1", 0, preset="watch")
    thread = threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()

    def post(route, data):
        url = f"http://127.0.0.1:{app.server_port}/api/{route}"
        with urllib.request.urlopen(url, data=data, timeout=10) as reply:
            return reply.read()

    try:
        buf = io.BytesIO()
        Image.new("RGB", SIZE, (56, 76, 199)).save(buf, format="PNG")
        ref = json.loads(post("upload", buf.getvalue()))["background"]
        request = {"project": recipe(), "width": 256, "time": 1.5, "transparent": True, "format": "png"}
        if nested:
            request["project"]["background"] = ref
        else:
            request["background"] = ref
        body = json.dumps(request).encode()
        for route in ["preview", "export"]:
            with Image.open(io.BytesIO(post(route, body))) as im:
                assert im.getpixel((90, 70)) == (56, 76, 199, 255)
                if route == "preview":
                    assert im.getpixel((0, 0)) == (214, 214, 214, 255)
                else:
                    assert im.getpixel((0, 0)) == CLEAR
    finally:
        app.shutdown()
        app.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("mode", ["blur", "pixelate"])
@pytest.mark.parametrize("supersample", [1, 2])
def test_invisible_source_colors_cannot_tint_visible_filter_pixels(mode, supersample):
    project = project_from_dict(recipe(mode))
    results = []
    for color in ((255, 0, 0, 0), (0, 0, 255, 0)):
        reference = Image.new("RGBA", SIZE, color)
        reference.paste((55, 123, 17, 255), (114, 20, 174, 140))
        frame = render_frame(project, 2, background=reference, transparent=True, supersample=supersample)
        results.append(frame.tobytes())
    assert results[0] == results[1]


def test_no_reference_needed_for_inactive_effects():
    project = replace(project_from_dict(recipe()), background=None)
    check_bounds(render_frame(project, 1, transparent=True), 0)
    check_bounds(render_frame(project, 3, transparent=True), 0)
    with pytest.raises(ProjectError, match="background"):
        render_frame(project, 2, background="transparent")


def test_explicit_transparent_uses_the_same_reference_in_each_output(tmp_path):
    project = project_from_dict(recipe())
    check_bounds(render_frame(project, 2, background="transparent", transparent=True), 128)
    path = writer.export_png(project, tmp_path / "test.png", time=2, background="transparent", transparent=True)
    with Image.open(path) as frame:
        check_bounds(frame, 128)
    frames = writer.iter_composited_frames(project, SIZE, background="transparent", transparent=True)
    check_bounds(list(frames)[4], 128)
    with pytest.raises(ProjectError, match="time"):
        render_frame(project, float("nan"), transparent=True)


def test_real_video_frame_boundary_and_relative_path(tmp_path, monkeypatch):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("Needs FFmpeg")
    folder = tmp_path / "clips"
    folder.mkdir()
    video = folder / "index.mkv"
    pixels = b"".join(bytes([n, 40, 60]) * 128 * 72 for n in range(32))
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "128x72",
            "-framerate",
            "25",
            "-i",
            "-",
            "-c:v",
            "ffv1",
            str(video),
        ],
        input=pixels,
        check=True,
        timeout=30,
    )
    data = recipe(start=0, intro=0, end=1.28, outro=0)
    data.update(background=video.name, fps=25, duration=1.28, width=128, height=72)
    src = folder / "clip.json"
    src.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    project = load_project(src)
    frames = list(writer.iter_composited_frames(project, (128, 72), transparent=True, supersample=1))
    for t, index in [(1.15999, 28), (1.16, 29), (1.20, 30)]:
        still = writer.export_png(project, tmp_path / "frame.png", time=t, transparent=True, supersample=1)
        with Image.open(still) as image:
            assert image.tobytes() == frames[index].tobytes()
            assert image.getpixel((40, 40)) == (index, 40, 60, 255)


def test_non_aligned_webm_edges_stay_clear(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or "libvpx-vp9" not in subprocess.check_output([ffmpeg, "-hide_banner", "-encoders"], text=True):
        pytest.skip("Needs FFmpeg with libvpx VP9")
    data = recipe("blur", rect=[17, 13, 65, 39], start=0.04, intro=0.36, outro=0.44, end=1.16)
    data.update(fps=25, duration=1.28, width=128, height=72, units="px")
    project = project_from_dict(data)
    frames = writer.iter_composited_frames(project, (128, 72), transparent=True)
    expected = b"".join(frame.getchannel("A").tobytes() for frame in frames)
    dest = writer.export(project, tmp_path / "odd.webm")
    decoded = subprocess.check_output(
        [
            ffmpeg,
            "-v",
            "error",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(dest),
            "-vf",
            "alphaextract",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=40,
    )
    assert len(decoded) == len(expected)
    for actual, wanted in zip(decoded, expected, strict=True):
        if wanted == 0:
            assert actual == 0
        else:
            assert abs(actual - wanted) <= 1


@pytest.mark.parametrize("fmt", ["png", "webm"])
@pytest.mark.parametrize("missing", [False, True])
def test_preserve_project_input_and_background_aliases(tmp_path, monkeypatch, fmt, missing):
    folder = tmp_path / "source"
    folder.mkdir()
    monkeypatch.chdir(tmp_path)
    bg = folder / "background.png"
    other = tmp_path / bg.name
    Image.new("RGB", SIZE, "blue").save(bg)
    Image.new("RGB", SIZE, "red").save(other)
    src = folder / "project.json"
    src.write_text(json.dumps({**recipe(), "background": bg.name}), encoding="utf-8")
    project = load_project(src)
    assert render_frame(project, 0).getpixel((0, 0)) == (0, 0, 255, 255)
    assert render_frame(project, 0, background=other.name).getpixel((0, 0)) == (255, 0, 0, 255)
    alias = folder / "alias.png"
    alias.hardlink_to(bg)
    for protected in [src, bg, alias, other]:
        before = protected.read_bytes()
        new = protected.parent / "new"
        target = new / ".." / protected.name if missing else protected
        with pytest.raises(writer.ExportError, match="inputs"):
            writer.export(project, target, fmt=fmt, background=other)
        assert protected.read_bytes() == before
        assert not new.exists()
    assert alias.samefile(bg)


def test_cli_checks_real_parent_before_creating_directories(tmp_path):
    source = tmp_path / "background.png"
    Image.new("RGB", (8, 8), "blue").save(source)
    before = source.read_bytes()
    recipe_path = tmp_path / "recipe.json"
    recipe_path.write_text(json.dumps({"background": source.name, "width": 8, "height": 8}))
    args = ["render", str(recipe_path), "--background", "color:#112233", "-o"]
    assert cli.main([*args, str(tmp_path / "new" / ".." / source.name)]) == 2
    assert source.read_bytes() == before and not (tmp_path / "new").exists()
    folder = tmp_path / "renders" / "sub"
    folder.mkdir(parents=True)
    link = tmp_path / "link"
    try:
        link.symlink_to(folder, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks not supported")
    assert cli.main([*args, str(link / ".." / "new" / ".." / source.name)]) == 0
    with Image.open(folder.parent / source.name) as frame:
        assert frame.getpixel((0, 0)) == (17, 34, 51, 255)
    assert source.read_bytes() == before


def test_background_hard_link_created_during_render_is_protected(tmp_path, monkeypatch):
    bg = tmp_path / "bg.png"
    Image.new("RGB", (8, 8), "blue").save(bg)
    project = project_from_dict({"background": str(bg)})
    out = tmp_path / "out.png"

    def render(*args):
        out.hardlink_to(bg)
        return Image.new("RGBA", (8, 8))

    monkeypatch.setattr(writer, "render_frame", render)
    with pytest.raises(writer.ExportError, match="inputs"):
        writer.export_png(project, out)
    assert out.samefile(bg)
    assert not list(tmp_path.glob(".callouts-*"))


def test_uploads_expire_with_their_own_studio():
    art = Image.new("RGBA", SIZE, "blue")
    with server.make_server("127.0.0.1", 0) as first, server.make_server("127.0.0.1", 0) as second:
        ref = first.register(art)
        assert first.lookup(ref) is art
        assert second.register(art) != ref
        with pytest.raises(ProjectError, match="unavailable"):
            second.lookup(ref)
    with pytest.raises(ProjectError, match="unavailable"):
        first.lookup(ref)


def test_extreme_portrait_preview_is_bounded_and_keeps_aspect_ratio():
    body = {"project": {"width": 640, "height": 3840, "background": "color:#0000ff"}, "width": 480}
    with Image.open(io.BytesIO(server._preview_png(body))) as im:
        assert im.size == (320, 1920)
        assert im.getpixel((0, 0)) == (0, 0, 255, 255)


@pytest.mark.parametrize(
    "bad",
    [
        {"project": []},
        {"theme": 42},
        {"background": True},
        {"width": False},
        {"time": {}},
        {"time": 10**400},
    ],
)
def test_invalid_studio_preview_fields_return_an_input_error(bad):
    with pytest.raises(ProjectError):
        server._preview_png({**{"project": {"width": 160, "height": 90}}, **bad})


def test_phone_image_orientation_and_metadata_are_handled_before_fitting(tmp_path):
    im = Image.new("RGB", (144, 256), "red")
    im.paste((0, 0, 255), (0, 128, 144, 256))
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "Synthetic camera"
    source = tmp_path / "oriented.jpg"
    im.save(source, quality=98, exif=exif)
    project = project_from_dict({"width": 256, "height": 144, "background": str(source)})
    dest = writer.export_png(project, tmp_path / "still.png", time=0)
    with Image.open(dest) as frame:
        assert frame.getpixel((22, 72))[2] > 235
        assert frame.getpixel((212, 72))[0] > 235
        assert not frame.getexif()
    with Image.open(source) as original:
        assert original.getexif()[274] == 6
