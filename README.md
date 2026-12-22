# Telestrate

A desktop app for reviewing video clips: scrub smoothly, mark sections, draw on the picture.

## Installing

On Windows, with [uv](https://docs.astral.sh/uv/), in PowerShell (use your own path to this folder):

```
uv tool install --python 3.12 "\\wsl.localhost\Ubuntu\home\you\projects\telestrate"
telestrate
```

Add `--reinstall` to update it after the code changes. On Linux, or in WSL, run it from this folder:

```
uv run telestrate [video]
```

Windows is the smoother of the two if you have the choice, as WSL adds a layer between the app and
the GPU.

## Shortcuts

Everything used while reviewing is under the left hand. Hovering any button shows its shortcut.

| Playback | |
| --- | --- |
| Space | Play / pause |
| A / D, or Left / Right | One frame back / forward |
| Shift+A / Shift+D, or Up / Down | Previous / next section (previous goes to the start of the current one first) |
| Shift+W / Shift+S, or Shift+Up / Shift+Down | Faster / slower by 25%, from 25% to 100% |
| R | Stop at the end of any section; playing again replays that section |
| G | Mute |

| Tools | |
| --- | --- |
| Q | Pencil |
| 1–9 | Color (right-click a swatch to change it; remembered) |
| Shift+wheel | Pencil thickness |
| E | Eraser: click a mark |
| S | Stopwatch: click to place it. It is hidden before the moment it was placed |
| C / Shift+C | Crop / remove crop |
| V or Esc | Move the picture, or drag a stopwatch |
| Wheel, middle-drag, F | Zoom at the cursor, pan with any tool, reset zoom |

| Editing | |
| --- | --- |
| Ctrl+Z | Undo any change to marks, sections or crop |
| Ctrl+Shift+Z or Ctrl+Y | Redo |
| Ctrl+E | Erase the last mark |
| Shift+E | Erase everything on screen |
| Z / X | Start / end a section at the playhead (inside a section: trim it) |
| Shift+X or Delete | Delete the section at the playhead |
| Ctrl+O | Open a video |

| Timeline | |
| --- | --- |
| Drag the ruler or the playhead | Scrub |
| Drag the filmstrip, or middle-drag anywhere | Pan |
| Ctrl+wheel / wheel | Zoom / pan |
| Click anywhere | Jump there |
| Drag in the lane at the bottom | Mark a section, or drag an edge to adjust one |

## How scrubbing stays smooth

`media/proxy.py` builds a 540p copy of the clip in a temporary file, in which every frame decodes
on its own in under a millisecond, so the UI draws it immediately. `media/frame_server.py` decodes
the full-resolution frame, and its neighbours, in the background and replaces it when ready.

## Development

```
uv run pytest
uv run ruff check
```

The tests run without a display, which means they do not cover OpenGL drawing. To capture the
picture from code use `Canvas.grabFramebuffer()`; `QWidget.grab()` leaves out the marks.
