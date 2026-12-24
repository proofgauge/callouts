"""Local studio server: dark-mode editor with live preview and export."""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from PIL import Image

from callouts.export import FORMATS, ExportError, export
from callouts.presets import list_project_presets, preset_project
from callouts.project import ProjectError, project_from_dict
from callouts.render import checkerboard, render_frame
from callouts.samples import list_samples
from callouts.themes import THEMES
from callouts.version import __version__

MAX_BODY = 4 * 1024 * 1024
_uploads: dict[str, Image.Image] = {}
_lock = threading.Lock()


def _project_from_payload(payload: dict[str, Any]):
    data = dict(payload.get("project") or {})
    bg = payload.get("background")
    if bg:
        data["background"] = bg
    return project_from_dict(data)


def _background_image(payload: dict[str, Any]) -> Image.Image | str | None:
    bg = payload.get("background")
    if bg and bg.startswith("upload:"):
        with _lock:
            return _uploads.get(bg[7:])
    return bg or None


def _preview_png(payload: dict[str, Any]) -> bytes:
    project = _project_from_payload(payload)
    width = int(payload.get("width") or 960)
    width = max(160, min(1920, width))
    height = max(90, int(round(width * project.height / project.width)))
    t = float(payload.get("time", project.duration * 0.75))
    theme = payload.get("theme") or None
    transparent = bool(payload.get("transparent"))
    bg = _background_image(payload)
    frame = render_frame(
        project,
        t,
        (width, height),
        background=bg if not isinstance(bg, Image.Image) else bg,
        transparent=transparent,
        supersample=1,
        theme=theme,
    )
    if transparent:
        canvas = checkerboard((width, height), 16)
        canvas.alpha_composite(frame.convert("RGBA"))
        frame = canvas
    buf = io.BytesIO()
    frame.convert("RGBA").save(buf, format="PNG")
    return buf.getvalue()


class StudioHandler(BaseHTTPRequestHandler):
    server_version = f"callouts-studio/{__version__}"

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
        return

    def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: Any) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), "application/json")

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("Request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            html = resources.files("callouts.studio").joinpath("static/index.html").read_bytes()
            self._send(HTTPStatus.OK, html, "text/html; charset=utf-8")
            return
        if url.path == "/api/state":
            query = parse_qs(url.query)
            preset = query.get("preset", [getattr(self.server, "preset", "watch")])[0]
            if preset not in list_project_presets():
                preset = "watch"
            self._json(
                HTTPStatus.OK,
                {
                    "version": __version__,
                    "themes": list(THEMES),
                    "presets": list(list_project_presets()),
                    "samples": list(list_samples()),
                    "formats": list(FORMATS),
                    "preset": preset,
                    "project": preset_project(preset).to_dict(),
                },
            )
            return
        if url.path.startswith("/api/preset/"):
            name = url.path.rsplit("/", 1)[-1]
            if name not in list_project_presets():
                self._json(HTTPStatus.NOT_FOUND, {"error": f"Unknown preset {name!r}"})
                return
            self._json(HTTPStatus.OK, preset_project(name).to_dict())
            return
        self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        url = urlparse(self.path)
        try:
            if url.path == "/api/upload":
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0 or length > 64 * 1024 * 1024:
                    raise ValueError("Upload must be between 1 byte and 64 MB")
                raw = self.rfile.read(length)
                image = Image.open(io.BytesIO(raw))
                image.load()
                key = f"{len(_uploads) + 1}"
                with _lock:
                    _uploads[key] = image.convert("RGBA")
                self._json(HTTPStatus.OK, {"background": f"upload:{key}", "size": list(image.size)})
                return
            payload = self._read_json()
            if url.path == "/api/preview":
                self._send(HTTPStatus.OK, _preview_png(payload), "image/png")
                return
            if url.path == "/api/validate":
                project = _project_from_payload(payload)
                self._json(HTTPStatus.OK, {"ok": True, "callouts": len(project.callouts)})
                return
            if url.path == "/api/export":
                project = _project_from_payload(payload)
                fmt = str(payload.get("format") or "png")
                if fmt not in FORMATS:
                    raise ValueError(f"Unknown format {fmt!r}")
                if payload.get("theme"):
                    from dataclasses import replace

                    project = replace(project, theme=str(payload["theme"]))
                bg = _background_image(payload)
                bg_arg: str | None
                tmp_bg: Path | None = None
                if isinstance(bg, Image.Image):
                    fd, name = tempfile.mkstemp(suffix=".png")
                    os.close(fd)
                    bg.convert("RGBA").save(name)
                    tmp_bg = Path(name)
                    bg_arg = str(tmp_bg)
                else:
                    bg_arg = bg
                transparent = bool(payload.get("transparent")) and fmt == "png"
                if transparent:
                    bg_arg = "transparent"
                with tempfile.TemporaryDirectory(prefix="callouts-studio-") as tmp:
                    out = Path(tmp) / f"callouts.{fmt}"
                    export(
                        project,
                        out,
                        fmt=fmt,
                        time=payload.get("time"),
                        background=bg_arg,
                        transparent=transparent,
                        supersample=2,
                    )
                    body = out.read_bytes()
                if tmp_bg is not None:
                    tmp_bg.unlink(missing_ok=True)
                mime = {
                    "png": "image/png",
                    "gif": "image/gif",
                    "webm": "video/webm",
                    "mp4": "video/mp4",
                }[fmt]
                self._send(
                    HTTPStatus.OK,
                    body,
                    mime,
                    {"Content-Disposition": f'attachment; filename="callouts.{fmt}"'},
                )
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
        except (ProjectError, ExportError, ValueError, OSError, json.JSONDecodeError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def make_server(host: str = "127.0.0.1", port: int = 8765, preset: str = "watch") -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), StudioHandler)
    server.preset = preset  # type: ignore[attr-defined]
    return server


def serve(host: str = "127.0.0.1", port: int = 8765, preset: str = "watch", open_browser: bool = True) -> None:
    server = make_server(host, port, preset)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"callouts studio {__version__} running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
