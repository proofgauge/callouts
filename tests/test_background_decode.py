import subprocess
import sys

import pytest

from callouts import video


def decoder(monkeypatch, code):
    spawn = subprocess.Popen
    children = []

    def start(cmd, **kwargs):
        assert "-frames:v" in cmd and "-xerror" in cmd
        child = spawn([sys.executable, "-c", code], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(video.shutil, "which", lambda name: "ffmpeg")
    monkeypatch.setattr(subprocess, "Popen", start)
    return children


def test_hold_only_after_clean_end(monkeypatch):
    decoder(monkeypatch, "import sys;sys.stdout.buffer.write(bytes([42,73,97])*4)")
    frames = list(video.iter_video_frames("input.mp4", (2, 2), 24, 3))
    assert len(frames) == 3
    frames[0].putpixel((0, 0), (0, 0, 0, 0))
    assert frames[1].getpixel((0, 0)) == frames[2].getpixel((0, 0)) == (42, 73, 97, 255)


@pytest.mark.parametrize(
    "code, message",
    [
        ("import sys;sys.stdout.buffer.write(bytes(13))", "Incomplete"),
        (
            "import sys;sys.stderr.write('x'*200000+'bad packet');sys.stdout.buffer.write(bytes(12));sys.exit(1)",
            "bad packet",
        ),
        ("import sys;sys.stdout.buffer.write(bytes(36));sys.exit(1)", "Could not decode"),
        ("pass", "any frame"),
    ],
)
def test_bad_background_does_not_freeze(monkeypatch, code, message):
    children = decoder(monkeypatch, code)
    with pytest.raises(video.VideoError, match=message) as error:
        list(video.iter_video_frames("input.mp4", (2, 2), 24, 3))
    assert len(str(error.value)) < 2200
    assert children[0].poll() is not None


def test_early_close_terminates_decoder(monkeypatch):
    children = decoder(
        monkeypatch, "import sys,time;sys.stdout.buffer.write(bytes(12));sys.stdout.flush();time.sleep(30)"
    )
    stream = video.iter_video_frames("input.mp4", (2, 2), 24, 3)
    next(stream)
    stream.close()
    assert children[0].poll() is not None
