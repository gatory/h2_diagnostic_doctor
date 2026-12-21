"""cuVSLAM on a recorded walk: where the head camera went, pair by pair.

Reads a walk folder from sync_capture/stereo_record (synced grey pairs + the camera's own timestamps), builds the
two-eye rig from the camera's factory calibration (slam_rig.py) and feeds every pair to cuVSLAM. Prints how much of
the walk it could follow and how far the camera went, and saves the path next to the pictures:
`cuvslam_odometry.csv` (or `cuvslam_slam.csv` with --slam): t_ns, tracked, forward/left/up in metres from the
start (the robot's convention), and the rotation (x, y, z, w; cuVSLAM's own camera frame). Reads files only.

Runs on the Thor in cuVSLAM's own environment (docs/SETUP.md, "Python environments on the Thor"), from bridge/:

    ~/venvs/cuvslam/bin/python features/stereo_depth/slam_replay.py ~/walks/office_loop --check   # first 5 pairs
    ~/venvs/cuvslam/bin/python features/stereo_depth/slam_replay.py ~/walks/office_loop
    ~/venvs/cuvslam/bin/python features/stereo_depth/slam_replay.py ~/walks/office_loop --slam    # + loop closing
"""

import argparse
import csv
import sys
import time
from pathlib import Path

import numpy as np

from slam_rig import CameraSpec, camera_specs, rig_for_walk
from walk_folder import read_walk, read_walk_info, walk_length

# cuVSLAM poses are OpenCV style (x right, y down, z forward): -> robot style (x forward, y left, z up)
OPENCV_TO_ROBOT = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]], dtype=np.float64)
PROGRESS_EVERY = 50
CHECK_PAIRS = 5


def import_cuvslam():
    try:
        import cuvslam
    except ImportError:
        sys.exit("cuvslam isn't in this Python: run with ~/venvs/cuvslam/bin/python (docs/SETUP.md)")
    return cuvslam


def set_field(thing, name: str, value) -> None:
    """Sets one cuVSLAM setting, or stops with the names it does have (the API changes between versions)."""
    if not hasattr(thing, name):
        known = [n for n in dir(thing) if not n.startswith("_")]
        sys.exit(f"cuVSLAM {type(thing).__name__} has no '{name}' in this version; it has: {known}")
    setattr(thing, name, value)


def make_camera(cuvslam, spec: CameraSpec, border_px: int):
    camera = cuvslam.Camera()
    set_field(camera, "size", spec.size)
    set_field(camera, "focal", spec.focal)
    set_field(camera, "principal", spec.principal)
    set_field(camera, "distortion", cuvslam.Distortion(cuvslam.Distortion.Model.Fisheye, list(spec.fisheye)))
    set_field(camera, "rig_from_camera", cuvslam.Pose(rotation=list(spec.rotation_xyzw),
                                                      translation=list(spec.translation_m)))
    for side in ("border_top", "border_bottom", "border_left", "border_right"):
        set_field(camera, side, border_px)
    return camera


def make_tracker(cuvslam, specs, border_px: int, slam: bool):
    rig = cuvslam.Rig()
    rig.cameras = [make_camera(cuvslam, spec, border_px) for spec in specs]
    odometry = cuvslam.Tracker.OdometryConfig()
    # the pictures are raw fisheye, not straightened: no "rows already match" shortcut
    if hasattr(odometry, "horizontal_stereo_camera"):
        odometry.horizontal_stereo_camera = False
    if hasattr(odometry, "async_sba"):
        odometry.async_sba = False                  # same answer every run of the same walk
    slam_config = cuvslam.Tracker.SlamConfig() if slam else None
    return cuvslam.Tracker(rig, odometry, slam_config)


def pose_parts(pose) -> tuple[np.ndarray, np.ndarray] | None:
    """(position in the robot's convention, quaternion xyzw) from a cuVSLAM pose, or None if it has none."""
    if pose is None:
        return None
    pose = getattr(pose, "pose", pose)              # a PoseWithCovariance holds a Pose
    if pose is None:
        return None
    position = OPENCV_TO_ROBOT @ np.asarray(pose.translation, dtype=np.float64)
    return position, np.asarray(pose.rotation, dtype=np.float64)


def describe(positions: list[np.ndarray], tracked: int, total: int, seconds: float) -> str:
    lines = [f"followed {tracked} of {total} pairs ({100 * tracked / max(total, 1):.0f} %), "
             f"{1000 * seconds / max(total, 1):.1f} ms per pair"]
    if len(positions) >= 2:
        path = np.array(positions)
        length = float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())
        end = path[-1] - path[0]
        lines.append(f"camera path {length:.2f} m long; ends {np.linalg.norm(end):.2f} m from where it started "
                     f"(forward {end[0]:+.2f}, left {end[1]:+.2f}, up {end[2]:+.2f})")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("walk", type=Path, help="folder recorded by sync_capture/stereo_record")
    parser.add_argument("--slam", action="store_true", help="also SLAM: loop closing when it sees a place again")
    parser.add_argument("--check", action="store_true", help=f"only the first {CHECK_PAIRS} pairs, printed one by one")
    parser.add_argument("--border", type=int, default=0, metavar="PX",
                        help="ignore this many pixels at every edge of both pictures (default 0)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cuvslam = import_cuvslam()
    info = read_walk_info(args.walk)
    rig = rig_for_walk(info.sensor_size, info.binning)
    if rig.size != (info.width, info.height):
        sys.exit(f"pictures are {info.width} x {info.height}, the calibration gives {rig.size}")
    specs = camera_specs(rig)
    print(f"cuVSLAM {cuvslam.get_version()}; walk {args.walk}: {walk_length(args.walk)} pairs of "
          f"{info.width} x {info.height}; right eye at {np.round(np.array(specs[1].translation_m) * 1000, 1)} mm")
    cuvslam.warm_up_gpu()
    tracker = make_tracker(cuvslam, specs, args.border, args.slam)

    out_path = Path(args.walk) / ("cuvslam_slam.csv" if args.slam else "cuvslam_odometry.csv")
    positions, tracked, total = [], 0, 0
    started = time.monotonic()
    with open(out_path, "w", newline="") as file:
        rows = csv.writer(file)
        rows.writerow(["t_ns", "tracked", "forward_m", "left_m", "up_m", "qx", "qy", "qz", "qw"])
        for pair in read_walk(args.walk):
            estimate, slam_pose = tracker.track(pair.t_ns, [pair.left, pair.right])
            parts = pose_parts(slam_pose if args.slam else estimate.world_from_rig)
            total += 1
            if parts is None:
                rows.writerow([pair.t_ns, 0, "", "", "", "", "", "", ""])
            else:
                position, rotation = parts
                tracked += 1
                positions.append(position)
                rows.writerow([pair.t_ns, 1, *np.round(position, 4), *np.round(rotation, 6)])
            if args.check:
                where = "lost" if parts is None else f"forward {parts[0][0]:+.3f} left {parts[0][1]:+.3f} up {parts[0][2]:+.3f} m"
                print(f"pair {pair.index}: t {pair.t_ns} ns, {where}")
                if total >= CHECK_PAIRS:
                    break
            elif total % PROGRESS_EVERY == 0:
                print(f"\r{total} pairs, {tracked} followed", end="", flush=True)
    print()
    print(describe(positions, tracked, total, time.monotonic() - started))
    print(f"saved {out_path}")


if __name__ == "__main__":
    main()
