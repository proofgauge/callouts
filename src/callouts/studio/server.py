"""Local studio server: dark-mode editor with live preview and export."""

from __future__ import annotations

import io
import json
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from PIL import Image, ImageOps

from callouts.export import FORMATS, ExportError, export
from callouts.presets import list_project_presets, preset_project
from callouts.project import Project, ProjectError, project_from_dict
from callouts.render import checkerboard, render_frame
from callouts.samples import list_samples
from callouts.themes import THEMES
from callouts.version import __version__

MAX_BODY = 4 * 1024 * 1024


class StudioServer(ThreadingHTTPServer):
    """Keep uploaded images scoped to one running editor."""

    def __init__(self, address: tuple[str, int], preset: str):
        self.preset = preset
        self._uploads: dict[str, Image.Image] = {}
        self._lock = threading.Lock()
        super().__init__(address, StudioHandler)

    def register(self, image: Image.Image) -> str:
        reference = "upload:" + uuid4().hex
        with self._lock:
            self._uploads[reference] = image
        return reference

    def lookup(self, reference: str) -> Image.Image:
        with self._lock:
            image = self._uploads.get(reference)
        if image is None:
            raise ProjectError("This upload is unavailable. Select the image again.")
        return image

    def server_close(self) -> None:
        super().server_close()
        with self._lock:
            self._uploads.clear()


def _project_from_payload(payload: dict[str, Any]) -> Project:
    raw = payload.get("project", {})
    if not isinstance(raw, dict):
        raise ProjectError("Project must be a JSON object")
    data = dict(raw)
    for key in ("background", "theme"):
        value = payload.get(key)
        if value is not None and value != "":
            if not isinstance(value, str):
                raise ProjectError(f"{key} must be a string")
            data[key] = value
    return project_from_dict(data)


def _background_image(project: Project, server: StudioServer | None) -> Image.Image | str | None:
    bg = project.background
    if bg and bg.startswith("upload:"):
        if server is None:
            raise ProjectError("The uploaded reference needs a running Studio")
        return server.lookup(bg)
    return bg or None


def _still_time(payload: dict[str, Any], project: Project) -> float:
    value = payload.get("time", project.duration * 0.75)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectError("Frame time must be a number")
    try:
        return float(value)
    except OverflowError as exc:
        raise ProjectError("Frame time is too large") from exc


def _preview_png(payload: dict[str, Any], server: StudioServer | None = None) -> bytes:
    project = _project_from_payload(payload)
    width = payload.get("width", 960)
    if isinstance(width, bool) or not isinstance(width, int):
        raise ProjectError("Preview width must be an integer")
    width = max(160, min(1920, width))
    # Bound both axes for portrait projects and keep the same aspect ratio.
    scale = min(width / project.width, 1920 / project.height)
    width, height = max(1, round(project.width * scale)), max(1, round(project.height * scale))
    t = _still_time(payload, project)
    transparent = bool(payload.get("transparent"))
    bg = _background_image(project, server)
    frame = render_frame(
        project,
        t,
        (width, height),
        background=bg,
        transparent=transparent,
        supersample=1,
        theme=project.theme,
    )
    if transparent:
        canvas = checkerboard((width, height), 16)
        canvas.alpha_composite(frame.convert("RGBA"))
        frame = canvas
    buf = io.BytesIO()
    frame.convert("RGBA").save(buf, format="PNG")
    return buf.getvalue()


class StudioHandler(BaseHTTPRequestHandler):
    server: StudioServer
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
        if not 0 <= length <= MAX_BODY:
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
                with Image.open(io.BytesIO(self.rfile.read(length))) as image:
                    upright = ImageOps.exif_transpose(image).convert("RGBA")
                    upright.info.clear()
                    reference = self.server.register(upright)
                    size = list(upright.size)
                self._json(HTTPStatus.OK, {"background": reference, "size": size})
                return
            payload = self._read_json()
            if url.path == "/api/preview":
                self._send(HTTPStatus.OK, _preview_png(payload, self.server), "image/png")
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
                bg = _background_image(project, self.server)
                transparent = bool(payload.get("transparent")) and fmt == "png"
                with tempfile.TemporaryDirectory(prefix="callouts-studio-") as tmp:
                    out = Path(tmp) / f"callouts.{fmt}"
                    if isinstance(bg, Image.Image):
                        # Keep the selected reference for loupes and timed effects.
                        # Both files are removed even if the encoder raises.
                        reference = Path(tmp) / "background.png"
                        bg.save(reference)
                        bg = str(reference)
                    export(
                        project,
                        out,
                        fmt=fmt,
                        time=_still_time(payload, project) if fmt == "png" else None,
                        background=bg,
                        transparent=transparent,
                        supersample=2,
                    )
                    body = out.read_bytes()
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
        except (ProjectError, ExportError, ValueError, OSError, Image.DecompressionBombError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def make_server(host: str = "127.0.0.1", port: int = 8765, preset: str = "watch") -> ThreadingHTTPServer:
    return StudioServer((host, port), preset)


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
