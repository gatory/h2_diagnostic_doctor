"""The room in 3D from a recorded walk, placed with cuVSLAM's camera path: what SLAM saw, as one map.

For every few pairs of a walk (sync_capture/stereo_record) that cuVSLAM followed (slam_replay.py's path file):
straighten the two eyes, work out depth (the same matching as depth_view), turn it into dots, and put them where
cuVSLAM says the camera was. All dots go into one map of 2 cm cubes (mapping.VoxelMap: each cube averages every dot
that fell in it), shown in a 3D window with the camera's path in red, and saved as `cuvslam_map.ply` in the walk
folder. Grey, because the walk keeps only the grey picture. Reads files only.

    # on the laptop (copy the walk over first: scp -r unitree@<thor>:~/walks/loop_1 ~/walks/)
    uv run --with opencv-python --with open3d python features/stereo_depth/slam_map.py ~/walks/loop_1
    # on the Thor, no window: only the .ply (then copy that over, it's much smaller than the walk)
    uv run --with opencv-python-headless --with open3d python features/stereo_depth/slam_map.py ~/walks/loop_1 --no-window
"""

import argparse
import csv
import sys
from pathlib import Path

import cv2
import numpy as np

from calibration import make_rectifier
from depth import compute_depth, make_matcher
from voxel_map import OPENCV_TO_ROBOT, VoxelMap, to_robot
from pointcloud import PointCloud, cloud_from_depth, write_ply
from slam_rig import rig_for_walk, rotation_from_xyzw
from walk_folder import read_walk, read_walk_info

NEAREST_M = 0.3
FARTHEST_M = 4.0                 # further than this the depth is too rough to place well
PIXEL_STEP = 2                   # every 2nd pixel of the depth picture: the 2 cm cubes are still filled


def read_path(path_file: Path) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """t_ns -> (rotation, position) of the left eye in the map, OpenCV style (x right, y down, z forward), for the
    pairs cuVSLAM followed. slam_replay writes the position the robot's way (forward, left, up): turned back here."""
    poses = {}
    with open(path_file, newline="") as file:
        for row in csv.DictReader(file):
            if row["tracked"] != "1":
                continue
            robot = np.array([float(row["forward_m"]), float(row["left_m"]), float(row["up_m"])])
            rotation = rotation_from_xyzw([float(row[k]) for k in ("qx", "qy", "qz", "qw")])
            poses[int(row["t_ns"])] = (rotation, OPENCV_TO_ROBOT.T @ robot)
    return poses


def place(points_straightened: np.ndarray, straightening: np.ndarray, rotation: np.ndarray,
          position: np.ndarray) -> np.ndarray:
    """Dots measured in the straightened left view -> the map. Straightening turned the left eye's view by
    `straightening` (X_straight = straightening @ X_eye); cuVSLAM's pose is the eye's own, before that turn."""
    in_eye = points_straightened @ straightening       # = straightening.T @ X for each row
    return in_eye @ rotation.T + position


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("walk", type=Path, help="folder recorded by sync_capture/stereo_record, replayed by slam_replay")
    parser.add_argument("--path", choices=("slam", "odometry"), default="slam",
                        help="which of slam_replay's path files to use (default slam, falls back to odometry)")
    parser.add_argument("--step", type=int, default=3, help="use every Nth followed pair (default 3: ~3 per second)")
    parser.add_argument("--width", type=int, default=640, help="width of the straightened pictures (default 640)")
    parser.add_argument("--fov", type=float, default=90.0, help="degrees of view kept when straightening (default 90)")
    parser.add_argument("--no-window", action="store_true", help="only save the .ply")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    path_file = args.walk / f"cuvslam_{args.path}.csv"
    if not path_file.exists():
        other = args.walk / "cuvslam_odometry.csv"
        if not other.exists():
            sys.exit(f"no path in {args.walk}: run slam_replay.py on it first")
        path_file = other
    poses = read_path(path_file)
    info = read_walk_info(args.walk)
    rig = rig_for_walk(info.sensor_size, info.binning)
    out_size = (args.width, round(args.width * rig.size[1] / rig.size[0]))
    rectifier = make_rectifier(rig, out_size, args.fov)
    matcher, world, path = make_matcher(), VoxelMap(), []
    print(f"{path_file.name}: {len(poses)} placed pairs; using every {args.step}")

    used = 0
    for pair in read_walk(args.walk):
        pose = poses.get(pair.t_ns)
        if pose is None:
            continue
        used += 1
        if (used - 1) % args.step:
            continue
        rotation, position = pose
        left, right = (cv2.cvtColor(image, cv2.COLOR_GRAY2BGR) for image in (pair.left, pair.right))
        left, right = rectifier.straighten(left, right)
        depth = compute_depth(matcher, left, right, rectifier.focal_px, rectifier.baseline_m).depth_m
        seen = cloud_from_depth(depth[::PIXEL_STEP, ::PIXEL_STEP], left[::PIXEL_STEP, ::PIXEL_STEP],
                                rectifier.focal_px / PIXEL_STEP, NEAREST_M, FARTHEST_M)
        straightened = seen.points_m.astype(np.float64) @ OPENCV_TO_ROBOT      # back to OpenCV's frame
        world.add(place(straightened, rectifier.left_rotation, rotation, position), seen.colours_rgb)
        path.append(position)
        print(f"\rpair {pair.index}: {len(world):,} cubes", end="", flush=True)
    print()
    if not path:
        sys.exit("no pair of the walk has a pose: did slam_replay follow it?")

    points, colours = world.points()
    points = to_robot(points)
    out = args.walk / "cuvslam_map.ply"
    write_ply(out, PointCloud(points.astype(np.float32), colours.round().astype(np.uint8)))
    print(f"map: {len(points):,} dots from {len(path)} pairs, saved {out}")
    if not args.no_window:
        show(points, colours / 255, to_robot(np.array(path)))


def show(points: np.ndarray, colours: np.ndarray, path: np.ndarray) -> None:
    import open3d as o3d
    cloud = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(points))
    cloud.colors = o3d.utility.Vector3dVector(colours)
    shown = [cloud, o3d.geometry.TriangleMesh.create_coordinate_frame(size=0.3)]   # red forward, green left, blue up
    if len(path) >= 2:
        line = o3d.geometry.LineSet(o3d.utility.Vector3dVector(path),
                                    o3d.utility.Vector2iVector([[i, i + 1] for i in range(len(path) - 1)]))
        line.paint_uniform_color([1, 0, 0])
        shown.append(line)
    o3d.visualization.draw_geometries(shown, window_name="cuVSLAM map", front=[-1, 0, 0.6], lookat=path.mean(axis=0),
                                      up=[0, 0, 1], zoom=0.5)


if __name__ == "__main__":
    main()
