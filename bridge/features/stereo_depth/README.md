# features/stereo_depth

Distance from the head stereo camera. A first step towards depth features and SLAM, built on what we already have:
the camera relay's pictures and the camera's factory calibration (`docs/CAMERAS.md`, "Calibration"). Read-only:
it reads the relay and never commands the robot. Not part of `h2_bridge` and never imported by it.

## Run it

From `bridge/`, on your laptop or the Thor. OpenCV isn't one of the bridge's dependencies, so `uv run --with` brings
it in for the run (`opencv-python` has the window; the tests use `opencv-python-headless`).

```bash
# live, from the Thor's relay (the dashboard's head cameras must work)
uv run --with opencv-python python features/stereo_depth/depth_view.py
uv run --with opencv-python python features/stereo_depth/depth_view.py --relay http://127.0.0.1:8090   # on the Thor

# two saved pictures, no robot (any size with the camera's shape, e.g. full 2560 x 1984)
uv run --with opencv-python python features/stereo_depth/depth_view.py --images ../temp/cam0.jpg ../temp/cam1.jpg

# + people: a box around each person with their distance and direction
uv run --with opencv-python --with onnxruntime python features/stereo_depth/depth_view.py --people

# tests: the maths with made-up points and pictures
uv run --with opencv-python-headless --with pytest pytest features/stereo_depth/tests
```

If no window opens on Fedora (Wayland), try `QT_QPA_PLATFORM=xcb` in front of the command.

**The window:** the two straightened eyes on top, with green row lines (a thing seen by both eyes should sit on
the same row in both), the depth below (red near, blue far, black = no match), and notes on the right. Click the
left eye or the depth to read the distance there (the median over 7 x 7 pixels). Keys: `q` quit, space pause,
`l` lines, `s` save (pictures and depth to `bridge/outputs/stereo_depth/`).

With `--people`, each person gets a magenta box on the left eye and the depth, labelled with their distance and
direction (`+` = the robot's left, `-` = its right). The distance is the median depth over the torso (the middle of
the box), so the wall behind them doesn't count. The detector is socialize's YOLOX-tiny
(`features/socialize/models/yolox_tiny.onnx`, gitignored; the tool prints the download command if it's missing).

Options: `--fov` (degrees kept when straightening, default 90: wider shows more, narrower gives more detail),
`--width` (of the straightened pictures, default 640).

## How it works

| File | Job |
|---|---|
| `calibration.py` | the calibration (`HEAD_CAMERA`), scaled to the picture's size; `make_rectifier()` builds the maps that turn the two fisheye pictures into flat ones with matching rows |
| `depth.py` | matches each left pixel in the right picture (OpenCV's StereoSGBM: no model, no GPU), turns the shift into metres (`focal x eye distance / shift`), colours it |
| `people.py` | finds people in the straightened left eye (YOLOX-tiny, CPU, ~70 ms) and reads each one's torso distance and direction from the depth |
| `relay_frames.py` | one thread per eye reading the relay's `/head/0` and `/head/1`, keeping only the newest picture |
| `depth_view.py` | the window, clicks and keys |

## What to expect, and its limits

- **Accuracy** at the default (640 wide, 90°, focal 320 px), if matching is off by half a pixel: about ±3 cm at
  1 m, ±10 cm at 2 m, ±24 cm at 3 m, getting worse with the square of the distance. Past ~6 m the shift is under
  3 pixels: rough. A wider `--width` (the relay's pictures are only 640 wide, so this mostly helps with saved
  full-size pictures) or a narrower `--fov` improves it.
- **Nearest:** about 0.3 m (the largest shift searched is 64 px).
- **Black stripe on the left** of the depth, 64 px wide: those left pixels have no partner in the right eye's view.
- **Holes** on plain surfaces (white walls, ceiling tiles): nothing to match.
- **Only for still scenes.** The relay sends each eye separately, so a pair is the newest picture from each, not
  two taken at the same instant. The note shows how far apart they *arrived* (network included). Someone walking
  past gets a wrong distance. Synced capture is in `temp/backlog.md`.
- **People:** found on the straightened view only (the middle 90° by default), and only as "person": it can't tell
  who. Someone half hidden or too close for the matching (under ~0.3 m) gets `? m`.
- **Not checked against a tape measure yet.** That's the next test: a flat target at 1, 2 and 3 m.
