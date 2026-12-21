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

# 3D point cloud from one pair, saved as .ply (+ a 3D window with Open3D)
uv run --with opencv-python python features/stereo_depth/pointcloud.py --images ../temp/cam0.jpg ../temp/cam1.jpg
uv run --with opencv-python --with open3d python features/stereo_depth/pointcloud.py --images ../temp/cam0.jpg ../temp/cam1.jpg --show
uv run --with opencv-python python features/stereo_depth/pointcloud.py --relay http://127.0.0.1:8090   # one pair, on the Thor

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

## Point cloud

`pointcloud.py` turns one pair into 3D dots: every pixel with a depth between 0.3 and 5 m (`--far` to change)
becomes a dot, coloured from the left eye, saved as `bridge/outputs/stereo_depth/<date>_<time>_cloud.ply`. The .ply
opens in any 3D viewer (MeshLab, CloudCompare, Blender, Open3D); `--show` opens one with Open3D. The dots are in metres
from the left eye, in the robot's convention (x forward, y left, z up, like the URDF and ROS), so later they can be
placed on the robot's head once the camera's angle there is known.

It's one picture from one spot: nothing moves and nothing builds up. A map that grows as the robot walks needs the
camera's position at each moment, which is SLAM's job (`temp/backlog.md`, "Head stereo camera").

**First run, 2026-12-21** (the saved pair, 1280 wide: about 610,000 dots): seen from the camera, the dots redraw the
photo (table, chair, ceiling lights). From the side, floor and ceiling are two straight, parallel slopes, as flat
surfaces should be with the head tilted down (~25°). Their distance apart looks high, as expected while depth reads
6-11% too far. Expect stripes at a distance: the depth comes in steps there (one pixel of shift is ~0.5 m at 4 m).

## Toward SLAM

- **The eyes are hardware-synced** (measured 2026-12-21: 6 µs apart, 15 µs at most): `sync_capture/stereo_times.cpp`,
  built on the Thor with CMake; result and how to read Argus's timestamps in `docs/CAMERAS.md`.
- **cuVSLAM** lives in its own environment on the Thor, `~/venvs/cuvslam`, not the bridge's: how to install it and
  why it's separate are in `docs/SETUP.md`, "Python environments on the Thor".
- `live_map.py` places pictures with Open3D's odometry for now; cuVSLAM is meant to replace that part.
- **First cuVSLAM run, step by step (on the Thor):** record a walk with the synced capture, then replay it through
  cuVSLAM (below).
- **What cuVSLAM 17.0.1 takes** (checked on the Thor 2026-12-21, `warm_up_gpu()` works): a `Rig` of two `Camera`s,
  each with size, focal, principal point, `Distortion.Fisheye` (k1-k4, "100% compatible with OpenCV fisheye", so
  `HEAD_CAMERA`'s numbers go in as they are; the raw fisheye pictures, not straightened ones), `rig_from_camera`
  (where the eye sits: the chip's left-to-right offset) and borders (to cut off the head shell). Then
  `Tracker(rig, odom_config, slam_config)` and `track(timestamp_ns, [left, right])` per pair, grey NumPy arrays,
  eyes within 1 ms of each other (ours: 6 µs). Poses are OpenCV-style (x right, y down, z forward). It also takes masks,
  IMU readings (`register_imu_measurement`), and can `save_map` / `localize_in_map`.

## Recording a walk and running cuVSLAM on it (Thor)

`sync_capture/stereo_record` (C++, Argus) saves synced grey pairs while the robot walks: both eyes in one capture
session (6 µs apart), the grey picture halved to 1280 x 992 by averaging 2 x 2 pixels, every 3rd pair (10/s), each
pair stamped with the camera's own start-of-frame time. `slam_replay.py` (NumPy + cuVSLAM, no OpenCV) builds the
two-eye rig from the factory calibration (`head_camera.py`, `slam_rig.py`), feeds the walk to cuVSLAM and saves the
camera's path next to the pictures.

```bash
# once: copy and build (from a laptop terminal: scp -r bridge/features/stereo_depth unitree@<thor>:~/stereo_depth)
cd ~/stereo_depth/sync_capture && mkdir -p build && cd build && cmake .. > /dev/null && make

# record: Ctrl-C ends the walk, ~25 MB/s on disk. One program per camera: the relay only opens a camera while
# someone watches it, so stopping it is only needed if the dashboard's head cameras are open
sudo systemctl stop h2-camera-relay
~/stereo_depth/sync_capture/build/stereo_record ~/walks/first_try          # --every 1: all 30/s; --full: 2560 x 1984
sudo systemctl start h2-camera-relay

# replay through cuVSLAM (its own environment, docs/SETUP.md)
cd ~/stereo_depth
~/venvs/cuvslam/bin/python slam_replay.py ~/walks/first_try --check        # first 5 pairs, one line each
~/venvs/cuvslam/bin/python slam_replay.py ~/walks/first_try                # the whole walk -> cuvslam_odometry.csv
~/venvs/cuvslam/bin/python slam_replay.py ~/walks/first_try --slam         # + loop closing -> cuvslam_slam.csv
```

**Seeing it in 3D:** `slam_map.py` builds the room from the walk, placing each pair's dots where cuVSLAM says the
camera was (2 cm cubes, grey), and saves `cuvslam_map.ply` in the walk folder; it shows the map with the camera's path
in red unless `--no-window`. A walk is ~2.5 MB a pair, so build the map on the Thor and copy only the .ply:

```bash
# Thor
cd ~/stereo_depth && uv run --no-project --with numpy --with opencv-python-headless python slam_map.py ~/walks/loop_1 --no-window
# laptop
scp unitree@<thor>:~/walks/loop_1/cuvslam_map.ply ~/walks/
uv run --no-project --with open3d python -c "import open3d as o3d; o3d.visualization.draw_geometries([o3d.io.read_point_cloud('/home/$USER/walks/cuvslam_map.ply')])"
```

The path file has, per pair: the camera's time, whether cuVSLAM followed it, where the camera was (forward / left /
up in metres from the start, the robot's convention) and its rotation. The summary says how much of the walk was
followed, how long the path was and how far from the start it ended (walk a loop back to the start: that last number
is the drift).

**First run, 2026-12-21:** a 43 s recording (431 pairs, 0 dropped, eyes at most 15 µs apart): cuVSLAM followed
**431 of 431 pairs at 2.3 ms each** (the camera gives one every 100 ms), path 4 cm, ending 1 cm from its start, with
the robot standing (so ~1 cm of drift in 43 s, still). `--slam` gave the same. A walk with real movement is next.
A Ctrl-C that landed inside Argus's own threads once broke its link to nvargus-daemon (the recording ended 15 s late,
the pairs were fine); since then only one thread of ours catches Ctrl-C. The head shell shows in the inner
bottom corner of each eye: `--border PX` cuts a band off every edge until there's a proper mask.

## How it works

| File | Job |
|---|---|
| `calibration.py` | `make_rectifier()` builds the maps that turn the two fisheye pictures into flat ones with matching rows |
| `depth.py` | matches each left pixel in the right picture (OpenCV's StereoSGBM: no model, no GPU), turns the shift into metres (`focal x eye distance / shift`), colours it |
| `people.py` | finds people in the straightened left eye (YOLOX-tiny, CPU, ~70 ms) and reads each one's torso distance and direction from the depth |
| `head_camera.py` | the factory calibration as plain numbers (`HEAD_CAMERA`), scaled or binned to a picture's size; NumPy only |
| `slam_rig.py` | the two eyes as cuVSLAM wants them: size, focal, centre, fisheye curve, where each sits (`camera_specs`) |
| `walk_folder.py` | reads a recorded walk (PGM pairs + `times.csv` + `walk.json`); NumPy only |
| `slam_replay.py` | cuVSLAM on a walk: path and summary |
| `slam_map.py` | the walk's dots placed along cuVSLAM's path: one 3D map (.ply, window) |
| `voxel_map.py` | the 2 cm cube map (`VoxelMap`) and the OpenCV -> robot turn; NumPy only |
| `sync_capture/` | C++ on the Thor: `stereo_times` measures the sync, `stereo_record` records walks |
| `mapping.py`, `live_map.py`, `pair_files.py` | the live map (Open3D odometry + averaged 2 cm cubes), its record/replay |
| `pointcloud.py` | depth picture -> 3D dots (pinhole maths on the straightened left eye), `.ply` writer, optional Open3D window |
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
