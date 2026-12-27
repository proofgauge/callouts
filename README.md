# callouts

Animated **video and image annotation callouts** for YouTube explainers, tech breakdowns and documentaries.
Leader lines with label cards, magnifying loupes, pulsing target rings, focus boxes, redaction bars and curved arrows,
rendered on the CPU with 2× supersampling for crisp, broadcast-grade edges.

![callouts demo](docs/demo.gif)

![callouts proof sheet](docs/proof-sheet.png)

## Features

| Primitive | What it does |
| --- | --- |
| `leader` | Elbow or straight leader line that draws on from a dot anchor into a styled label card (title + detail). |
| `loupe` | Circular or rectangular magnifier with tangent connector lines, crisp border and optional caption chip. |
| `ring` | Pulsing concentric target ring or radar reticle around a focal point. |
| `box` | Animated corner-bracket, solid or dashed bounding box with optional dim-outside spotlight and tag. |
| `redact` | Animated black-bar redaction, or pixelation / Gaussian blur strip; `reveal` retracts the cover. |
| `arrow` | Curved Bézier pointer arrow with a smooth draw-on stroke and arrowhead. |

- **Four themes**: `editorial-vox`, `forensic-hud`, `museum-ink`, `minimal-white`, each with its own type, colour and card styling. Any callout can override `theme` or `accent`.
- **Outputs**: PNG (over an image or transparent alpha), animated GIF, transparent VP9 WebM (alpha), and H.264 MP4 composited over an input image or video through FFmpeg.
- **Timing**: per-callout `start`, `end`, `intro` and `outro`, with eased draw-on and fade-out.
- **Studio**: `callouts studio` starts a local dark-mode editor with a JSON project editor, theme and background pickers, timeline scrubber, live preview, click-to-copy coordinates and export.
- **Samples**: four procedural backgrounds (`watch`, `circuit`, `map`, `street`) with matching presets.

## Install

```bash
pip install .
# FFmpeg is required for GIF, WebM and MP4 output
```

## Quick start

```bash
callouts presets                       # watch, circuit, map, street
callouts render watch -o watch.mp4     # composite over the preset background
callouts render watch -o overlay.webm  # transparent VP9 overlay for your editor
callouts render map -o map.gif
callouts render street -o still.png --time 4.0
callouts render street -o alpha.png --transparent
callouts init circuit -o project.json  # start from a preset
callouts studio                        # open the local Web UI
```

## Project format

Coordinates are normalized (0–1) by default; set `"units": "px"` to use pixels.

```json
{
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "duration": 5.0,
  "theme": "editorial-vox",
  "background": "sample:watch",
  "callouts": [
    { "type": "leader", "anchor": [0.405, 0.40], "label": [0.25, 0.19],
      "title": "Third wheel", "detail": "Steps the speed down toward the escapement", "start": 0.2 },
    { "type": "loupe", "target": [0.557, 0.437], "loupe": [0.84, 0.66], "radius": 0.055, "zoom": 2.6,
      "caption": "2.6x detail", "start": 1.1 },
    { "type": "ring", "target": [0.5, 0.5], "radius": 0.06, "style": "reticle", "start": 1.6 },
    { "type": "box", "rect": [0.36, 0.70, 0.28, 0.26], "style": "brackets", "dim": true, "title": "Escapement" },
    { "type": "redact", "rect": [0.18, 0.47, 0.045, 0.068], "mode": "pixelate" },
    { "type": "arrow", "from": [0.2, 0.8], "to": [0.45, 0.6], "curve": 0.25 }
  ]
}
```

`background` accepts an image or video path, `sample:<name>`, `color:#rrggbb` or `transparent`.

### Transparent effects

Place a source image or video in `background` when using a loupe, blur or
pixelation. Use `--transparent` for a PNG overlay or choose WebM for an
animation. A running blur or pixelation needs a reference image. A missing
reference stops the export so you can correct the project.

Only the active, filtered part of a rectangle is included in an overlay.
Outside that area, a transparent PNG stores zero for all four channels
unless another visible annotation covers the pixel. The `intro`, `outro`
and `reveal` settings control the visible region. Custom timing survives
a project round trip. Studio preview and export use the same reference.
VP9 uses lossless encoding after conversion to 8-bit 4:2:0 to keep the
alpha edges clear. Files can grow, and a decoded partial alpha value may
differ by one level. For alpha playback use a compatible decoder such as
FFmpeg's `libvpx-vp9`.

Treat these effects as presentation tools. A blur can leave details
recognizable, a loupe intentionally copies part of the reference, and
a timed mask can reveal the source during transitions. Remove sensitive
material from the source itself before sharing a project or video.

## Library

```python
from callouts.presets import preset_project
from callouts.render import render_frame
from callouts.export import export

project = preset_project("map")
render_frame(project, 3.0).save("frame.png")
export(project, "map.webm")
```

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
python scripts/build_docs.py   # regenerate docs/proof-sheet.png and docs/demo.gif
```

## License

MIT © proofgauge

## Replacing an existing export

For annotation stills and animations, choose a regular file in a writable directory with enough room for a new copy. The exporter prepares the replacement beside the destination. It only replaces the previous file after a successful write and a nonempty result. Symlinks and directory destinations are rejected for these file outputs. A nonempty file can still contain invalid media.

Use separate paths for the recipe, reference and output. The CLI and
exports from a project opened with `load_project` reject a destination that
points to the loaded recipe or a background file, including hard links.
For example, `new/../background.png` cannot replace the input
`background.png` even if `new` is missing. The exporter follows directory
symlinks and checks the destination again before replacement.
A relative reference in the recipe is looked up beside that file first.
An explicit command-line override is looked up in the current directory
first. Photos are oriented before fitting. Camera metadata is omitted
from the rendered copy.

Sequence directories used to assemble an animation remain separate from the final file.

Covered entry points include `export_png`, `export_animation`. Run `python -m pytest -q tests/test_output_commit.py` to exercise interrupted and successful writes.

## Short and damaged backgrounds

A normally decoded clip shorter than the overlay holds its last frame.
Partial frames and FFmpeg decode errors now stop export so a damaged clip
cannot silently become a freeze frame. The decoder reads only the requested
number of frames. Closing an unfinished frame iterator stops its FFmpeg process.

A PNG from a video selects the frame at the requested time. For example,
1.16 seconds at 25 fps selects frame 29, counting from zero. Seeking to a
late frame still takes time because the decoder reads from the beginning.
The exporter retains just the latest frame while checking for late decoder
errors. On Linux, selecting frame 239 of a 960×540 video reduced peak
Python process RSS from about 515 MiB to 47 MiB in a local comparison.
Both the opaque and transparent PNGs retained their decoded pixels.

Run `python -m pytest -q tests/test_transparent_effects.py` to check timing,
alpha coverage, uploads and input protection. Video checks need FFmpeg.

### Studio uploads

Each running Studio keeps its own upload references in memory until you
close it. Switching presets returns to the selected preset's background.
A delayed response from the previous image cannot override that choice.
Re-select local images after restarting Studio. The JSON editor does not
embed uploaded files.

### Small screens

The Studio adapts its controls and preview to narrow windows. Resizing the page leaves the export dimensions unchanged.

To check the layout locally, start `callouts studio` on the loopback address.
With Node.js, Playwright and Chromium installed, run the command below in a
second terminal. Set `STUDIO_URL` to the local URL printed by Studio.
The test checks the actual page at eight widths from 320 to 1280 pixels,
uploads a synthetic image, changes presets during a pending request and
checks a downloaded PNG. Set `STUDIO_BROWSER` to `firefox` or `webkit`
to run it with another installed engine. Playwright is only needed for
this test.

```sh
node tests/check-studio.cjs "$STUDIO_URL"
```
