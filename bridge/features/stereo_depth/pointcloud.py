"""A 3D point cloud from one stereo pair: every matched pixel becomes a dot in space, coloured from the left eye.

One pair, one spot: no movement and no map that grows (that's SLAM's job, later). Saved as a .ply file
(opens in MeshLab, CloudCompare, Blender, Open3D, three.js), and shown in a 3D window if Open3D is there.
Reads only: never commands the robot.

    uv run --with opencv-python python features/stereo_depth/pointcloud.py --images ../temp/cam0.jpg ../temp/cam1.jpg
    uv run --with opencv-python --with open3d python features/stereo_depth/pointcloud.py --images ../temp/cam0.jpg ../temp/cam1.jpg --show
    uv run --with opencv-python python features/stereo_depth/pointcloud.py            # one pair from the Thor's relay

The dots are in the robot's convention (as in the URDF and ROS): x forward, y left, z up, in metres,
measured from the left eye. Only the camera's own frame: where the camera sits on the head isn't known yet.
"""

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from depth import compute_depth, make_matcher
from depth_view import SAVE_DIR, THOR_RELAY, rectifier_for
from relay_frames import RelayPair

NEAREST_KEPT_M = 0.3             # nearer than this the matching can't see (largest shift searched)
FARTHEST_KEPT_M = 5.0            # farther than this a half-pixel error is over half a metre at 640 wide
RELAY_WAIT_S = 10.0


@dataclass(frozen=True)
class PointCloud:
    points_m: np.ndarray          # N x 3 float32: x forward, y left, z up
    colours_rgb: np.ndarray       # N x 3 uint8

    def __len__(self) -> int:
        return len(self.points_m)


def cloud_from_depth(depth_m: np.ndarray, left_bgr: np.ndarray, focal_px: float,
                     nearest_m: float = NEAREST_KEPT_M, farthest_m: float = FARTHEST_KEPT_M) -> PointCloud:
    """Each pixel with a depth in range -> a dot. The straightened left eye is a plain pinhole camera centred on the
    picture (make_rectifier), so a pixel u right of the centre at depth Z sits u * Z / f to the right."""
    height, width = depth_m.shape
    rows, columns = np.mgrid[0:height, 0:width].astype(np.float32)
    keep = np.isfinite(depth_m) & (depth_m >= nearest_m) & (depth_m <= farthest_m)
    forward = depth_m[keep]
    right = (columns[keep] - width / 2) * forward / focal_px
    down = (rows[keep] - height / 2) * forward / focal_px
    points = np.stack([forward, -right, -down], axis=1).astype(np.float32)
    colours = left_bgr[keep][:, ::-1].astype(np.uint8)
    return PointCloud(points, np.ascontiguousarray(colours))


def write_ply(path: Path, cloud: PointCloud) -> None:
    """Binary PLY: a short text header, then x y z (float) and red green blue (byte) per dot."""
    header = "\n".join([
        "ply", "format binary_little_endian 1.0", f"element vertex {len(cloud)}",
        "property float x", "property float y", "property float z",
        "property uchar red", "property uchar green", "property uchar blue", "end_header", ""])
    rows = np.empty(len(cloud), dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"),
                                       ("red", "u1"), ("green", "u1"), ("blue", "u1")])
    rows["x"], rows["y"], rows["z"] = cloud.points_m.T
    rows["red"], rows["green"], rows["blue"] = cloud.colours_rgb.T
    with open(path, "wb") as file:
        file.write(header.encode("ascii"))
        file.write(rows.tobytes())


def read_ply(path: Path) -> PointCloud:
    """Reads back what write_ply() wrote (for the tests and a quick look); not a general PLY reader."""
    data = Path(path).read_bytes()
    end = data.index(b"end_header\n") + len(b"end_header\n")
    count = next(int(line.split()[-1]) for line in data[:end].decode("ascii").splitlines()
                 if line.startswith("element vertex"))
    rows = np.frombuffer(data[end:], dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"),
                                            ("red", "u1"), ("green", "u1"), ("blue", "u1")], count=count)
    points = np.stack([rows["x"], rows["y"], rows["z"]], axis=1)
    colours = np.stack([rows["red"], rows["green"], rows["blue"]], axis=1)
    return PointCloud(points, colours)


def describe(cloud: PointCloud) -> str:
    if not len(cloud):
        return "no dots (nothing matched in range)"
    forward = cloud.points_m[:, 0]
    left = cloud.points_m[:, 1]
    up = cloud.points_m[:, 2]
    return (f"{len(cloud):,} dots; forward {forward.min():.2f} to {forward.max():.2f} m (median {np.median(forward):.2f}), "
            f"left/right {left.min():+.2f} to {left.max():+.2f} m, up/down {up.min():+.2f} to {up.max():+.2f} m")


def show(cloud: PointCloud) -> None:
    try:
        import open3d
    except ImportError:
        sys.exit("--show needs Open3D: add `--with open3d` to the uv run command, or open the .ply in any 3D viewer")
    shown = open3d.geometry.PointCloud()
    shown.points = open3d.utility.Vector3dVector(cloud.points_m.astype(np.float64))
    shown.colors = open3d.utility.Vector3dVector(cloud.colours_rgb.astype(np.float64) / 255)
    eye = open3d.geometry.TriangleMesh.create_coordinate_frame(size=0.2)   # red x forward, green y left, blue z up
    open3d.visualization.draw_geometries([shown, eye], window_name="head stereo point cloud",
                                         front=[-1, 0, 0.3], lookat=[2, 0, 0], up=[0, 0, 1], zoom=0.3)


def pair_from_relay(relay: str) -> tuple[np.ndarray, np.ndarray]:
    pair = RelayPair(relay)
    print(f"reading {relay}/head/0 and /head/1 (hold still: the two eyes aren't taken at the same instant)")
    try:
        deadline = time.monotonic() + RELAY_WAIT_S
        while time.monotonic() < deadline:
            if pair.error():
                sys.exit(pair.error())
            newest = pair.newest()
            if newest is not None:
                left, right = newest
                return left.image, right.image
            time.sleep(0.1)
        sys.exit(f"no pictures from {relay} in {RELAY_WAIT_S:.0f} s")
    finally:
        pair.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--relay", default=THOR_RELAY, help=f"camera relay address (default {THOR_RELAY})")
    parser.add_argument("--images", nargs=2, metavar=("LEFT", "RIGHT"), help="two saved pictures instead of the relay")
    parser.add_argument("--fov", type=float, default=90.0, help="degrees of view kept when straightening (default 90)")
    parser.add_argument("--width", type=int, default=640, help="width of the straightened pictures (default 640)")
    parser.add_argument("--far", type=float, default=FARTHEST_KEPT_M,
                        help=f"drop dots farther than this, in metres (default {FARTHEST_KEPT_M})")
    parser.add_argument("--show", action="store_true", help="open a 3D window (needs `--with open3d`)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.images:
        left_image, right_image = (cv2.imread(path) for path in args.images)
        if left_image is None or right_image is None:
            sys.exit(f"can't read {args.images}")
    else:
        left_image, right_image = pair_from_relay(args.relay)

    rectifier = rectifier_for(left_image, args)
    left, right = rectifier.straighten(left_image, right_image)
    depth = compute_depth(make_matcher(), left, right, rectifier.focal_px, rectifier.baseline_m)
    cloud = cloud_from_depth(depth.depth_m, left, rectifier.focal_px, farthest_m=args.far)

    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    path = SAVE_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_cloud.ply"
    write_ply(path, cloud)
    print(describe(cloud))
    print(f"saved {path}")
    if args.show:
        show(cloud)


if __name__ == "__main__":
    main()
