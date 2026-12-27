"""Command-line interface for callouts."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from callouts._output import staged_output
from callouts.export import FORMATS, ExportError, export
from callouts.presets import list_project_presets, preset_project
from callouts.project import Project, ProjectError, load_project, project_from_dict
from callouts.samples import generate_sample, list_samples
from callouts.themes import THEMES
from callouts.version import __version__


def _load(source: str) -> Project:
    if source in list_project_presets():
        return preset_project(source)
    return load_project(source)


def _apply_overrides(project: Project, args: argparse.Namespace) -> Project:
    changes = {}
    if getattr(args, "theme", None):
        changes["theme"] = args.theme
    if getattr(args, "fps", None):
        changes["fps"] = args.fps
    if getattr(args, "duration", None):
        changes["duration"] = args.duration
    if getattr(args, "size", None):
        w, h = args.size.lower().split("x")
        changes["width"], changes["height"] = int(w), int(h)
    return replace(project, **changes) if changes else project


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="callouts",
        description="Render animated annotation callouts (leaders, loupes, rings, boxes, redactions, arrows).",
    )
    parser.add_argument("--version", action="version", version=f"callouts {__version__}")
    sub = parser.add_subparsers(dest="command")

    render = sub.add_parser("render", help="render a project file or preset")
    render.add_argument("source", help="project JSON/YAML file, or a preset name")
    render.add_argument("-o", "--output", required=True, help="output path (.png, .gif, .webm, .mp4)")
    render.add_argument("--format", choices=FORMATS, help="override the format inferred from the extension")
    render.add_argument("--theme", choices=sorted(THEMES), help="override the project theme")
    render.add_argument("--background", help="background image/video, sample:<name>, color:#rrggbb or transparent")
    render.add_argument("--transparent", action="store_true", help="render callouts on a transparent canvas (PNG)")
    render.add_argument("--time", type=float, help="time in seconds for a PNG still")
    render.add_argument("--fps", type=int, help="override frame rate")
    render.add_argument("--duration", type=float, help="override duration in seconds")
    render.add_argument("--size", help="output size, e.g. 1280x720")
    render.add_argument("--supersample", type=int, default=2, choices=(1, 2, 3), help="anti-aliasing factor")

    val = sub.add_parser("validate", help="validate a project file")
    val.add_argument("source")

    sub.add_parser("themes", help="list available themes")
    sub.add_parser("presets", help="list built-in presets")

    init = sub.add_parser("init", help="write a preset project to a JSON file")
    init.add_argument("preset", choices=list_project_presets())
    init.add_argument("-o", "--output", required=True)

    sample = sub.add_parser("sample", help="generate a procedural sample background")
    sample.add_argument("name", choices=list_samples())
    sample.add_argument("-o", "--output", required=True)
    sample.add_argument("--size", default="1920x1080")

    studio = sub.add_parser("studio", help="launch the local Web UI")
    studio.add_argument("--host", default="127.0.0.1")
    studio.add_argument("--port", type=int, default=8765)
    studio.add_argument("--preset", default="watch", choices=list_project_presets())
    studio.add_argument("--no-browser", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "render":
            project = _apply_overrides(_load(args.source), args)
            out = export(
                project,
                args.output,
                fmt=args.format,
                time=args.time,
                background=args.background,
                transparent=args.transparent,
                supersample=args.supersample,
            )
            print(out)
            return 0
        if args.command == "validate":
            project = _load(args.source)
            print(f"ok: {len(project.callouts)} callout(s), theme={project.theme}")
            return 0
        if args.command == "themes":
            for name in THEMES:
                print(name)
            return 0
        if args.command == "presets":
            for name in list_project_presets():
                print(name)
            return 0
        if args.command == "init":
            project = preset_project(args.preset)
            project_from_dict(project.to_dict())
            with staged_output(Path(args.output)) as out:
                out.write_text(json.dumps(project.to_dict(), indent=2) + "\n", encoding="utf-8")
            print(args.output)
            return 0
        if args.command == "sample":
            w, h = args.size.lower().split("x")
            with staged_output(Path(args.output)) as out:
                generate_sample(args.name, int(w), int(h)).convert("RGB").save(out)
            print(args.output)
            return 0
        if args.command == "studio":
            from callouts.studio.server import serve

            serve(args.host, args.port, preset=args.preset, open_browser=not args.no_browser)
            return 0
    except (ProjectError, ExportError, OSError, ValueError) as exc:
        print(f"callouts: error: {exc}", file=sys.stderr)
        return 2
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
