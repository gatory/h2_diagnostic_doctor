"""A map that grows: each new depth picture is placed where the camera was, and added into one shared 3D grid.

Two jobs, both from Open3D:
- **Where the camera went** (odometry): compares the new picture + depth with the previous one and works out how the
  camera moved in between. Small errors add up over time (drift); nothing corrects them when the camera comes back
  to a place it saw before (that's SLAM's loop closing, for cuVSLAM later).
- **The map** (`VoxelMap`, ours): a grid of small cubes; each keeps the average position and colour of every dot that
  fell inside it, from every picture. Noise averages out and holes fill in as more pictures arrive; one dot per cube
  is shown and saved, so memory grows with the space seen, not with time. (Open3D's own growing TSDF maps came out
  empty in 0.20; its fixed-size one needs gigabytes for a room.)

Camera frame here is OpenCV's (x right, y down, z forward), as Open3D expects. `to_robot()` turns dots into the
robot's convention (x forward, y left, z up), measured from where the camera was at the first picture.
"""

from dataclasses import dataclass

import numpy as np
import open3d as o3d

from pointcloud import cloud_from_depth

VOXEL_M = 0.02                   # size of one map cube
MIN_DEPTH_SHARE = 0.05           # a picture with depth on fewer pixels than this can't be placed
FARTHEST_USED_M = 4.0            # depth beyond this isn't added (too rough at 640 wide)
NEAREST_USED_M = 0.3
MAX_STEP_M = 0.3                 # a jump larger than this between two pictures is a failed estimate, not a move
MAX_TURN_DEG = 20.0
PIXEL_STEP = 2                   # every 2nd pixel across and down: a quarter of the work, the map still dense at 2 cm
ODOMETRY_ITERATIONS = (10, 5, 3)  # per pyramid level, coarse to fine (Open3D's default 20, 10, 5)

# (x right, y down, z forward) -> (x forward, y left, z up)
OPENCV_TO_ROBOT = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]], dtype=np.float64)


@dataclass(frozen=True)
class Step:
    """What happened to one picture."""

    added: bool                   # went into the map
    lost: bool                    # odometry couldn't place it (skipped)
    pose: np.ndarray              # 4 x 4, camera -> first camera (OpenCV frame)
    note: str


def to_robot(points: np.ndarray) -> np.ndarray:
    return points @ OPENCV_TO_ROBOT.T


def step_is_believable(transform: np.ndarray) -> bool:
    moved_m = float(np.linalg.norm(transform[:3, 3]))
    turned = np.degrees(np.arccos(np.clip((np.trace(transform[:3, :3]) - 1) / 2, -1, 1)))
    return moved_m <= MAX_STEP_M and turned <= MAX_TURN_DEG


class VoxelMap:
    """Average position and colour per cube of VOXEL_M. Positions in the first camera's OpenCV frame.

    Each cube's three whole-number coordinates are packed into one number (21 bits each, so ±20 km at 2 cm), which
    keeps the merging a fast one-column sort instead of a slow row-by-row one.
    """

    _BITS = 21
    _OFFSET = 1 << (_BITS - 1)

    def __init__(self, voxel_m: float = VOXEL_M):
        self.voxel_m = voxel_m
        self._keys = np.zeros(0, dtype=np.int64)
        self._sums = np.zeros((0, 6), dtype=np.float64)        # x y z r g b, added up
        self._counts = np.zeros(0, dtype=np.float64)

    def _pack(self, points: np.ndarray) -> np.ndarray:
        cube = np.floor(points / self.voxel_m).astype(np.int64) + self._OFFSET
        return (cube[:, 0] << (2 * self._BITS)) | (cube[:, 1] << self._BITS) | cube[:, 2]

    def add(self, points: np.ndarray, colours_rgb: np.ndarray) -> None:
        if not len(points):
            return
        all_keys = np.concatenate([self._keys, self._pack(points)])
        all_values = np.vstack([self._sums, np.hstack([points, colours_rgb.astype(np.float64)])])
        all_counts = np.concatenate([self._counts, np.ones(len(points))])
        self._keys, cube = np.unique(all_keys, return_inverse=True)
        size = len(self._keys)
        self._sums = np.stack([np.bincount(cube, weights=all_values[:, i], minlength=size) for i in range(6)], axis=1)
        self._counts = np.bincount(cube, weights=all_counts, minlength=size)

    def __len__(self) -> int:
        return len(self._keys)

    def points(self, min_count: int = 1) -> tuple[np.ndarray, np.ndarray]:
        """One averaged dot per cube seen at least min_count times; colours 0-255 RGB."""
        keep = self._counts >= min_count
        means = self._sums[keep] / self._counts[keep, None]
        return means[:, :3], means[:, 3:]


class Mapper:
    """Feed it straightened left pictures with their depth; it keeps the camera's path and the map."""

    def __init__(self, size: tuple[int, int], focal_px: float, still: bool = False):
        width, height = size
        # odometry and map both work on every PIXEL_STEP-th pixel: the same camera with a smaller picture
        small_w, small_h, small_f = len(range(0, width, PIXEL_STEP)), len(range(0, height, PIXEL_STEP)), focal_px / PIXEL_STEP
        self.intrinsic = o3d.camera.PinholeCameraIntrinsic(small_w, small_h, small_f, small_f, small_w / 2, small_h / 2)
        self.still = still
        self.focal_px = focal_px
        self.map = VoxelMap()
        self.pose = np.eye(4)
        self.path: list[np.ndarray] = []           # camera positions (OpenCV frame), one per added picture
        self._previous: o3d.geometry.RGBDImage | None = None
        self._option = o3d.pipelines.odometry.OdometryOption(
            iteration_number_per_pyramid_level=o3d.utility.IntVector(list(ODOMETRY_ITERATIONS)))
        self._jacobian = o3d.pipelines.odometry.RGBDOdometryJacobianFromHybridTerm()

    def _rgbd(self, left_bgr: np.ndarray, depth_m: np.ndarray) -> o3d.geometry.RGBDImage:
        """The (already shrunk) picture as Open3D's odometry wants it: grey levels + depth, holes as 0."""
        depth = np.ascontiguousarray(np.nan_to_num(depth_m, nan=0.0), dtype=np.float32)
        depth[(depth < NEAREST_USED_M) | (depth > FARTHEST_USED_M)] = 0.0
        colour = o3d.geometry.Image(np.ascontiguousarray(left_bgr[:, :, ::-1]))
        return o3d.geometry.RGBDImage.create_from_color_and_depth(
            colour, o3d.geometry.Image(depth), depth_scale=1.0, depth_trunc=FARTHEST_USED_M,
            convert_rgb_to_intensity=True)

    def add(self, left_bgr: np.ndarray, depth_m: np.ndarray) -> Step:
        usable = np.isfinite(depth_m) & (depth_m >= NEAREST_USED_M) & (depth_m <= FARTHEST_USED_M)
        if usable.mean() < MIN_DEPTH_SHARE:
            return Step(False, True, self.pose.copy(), "lost: too little depth in this picture (skipped)")
        left_bgr = left_bgr[::PIXEL_STEP, ::PIXEL_STEP]
        depth_m = depth_m[::PIXEL_STEP, ::PIXEL_STEP]
        rgbd = self._rgbd(left_bgr, depth_m)
        if self._previous is not None and not self.still:
            moved = self._odometry(rgbd)
            if moved is None:
                return Step(False, True, self.pose.copy(), "lost: couldn't tell how the camera moved (skipped)")
            self.pose = self.pose @ moved
        seen = cloud_from_depth(depth_m, left_bgr, self.focal_px / PIXEL_STEP, NEAREST_USED_M, FARTHEST_USED_M)
        in_camera = seen.points_m.astype(np.float64) @ OPENCV_TO_ROBOT          # back to OpenCV's frame
        in_map = in_camera @ self.pose[:3, :3].T + self.pose[:3, 3]
        self.map.add(in_map, seen.colours_rgb)
        self._previous = rgbd
        self.path.append(self.pose[:3, 3].copy())
        return Step(True, False, self.pose.copy(), "added")

    def _odometry(self, rgbd: o3d.geometry.RGBDImage) -> np.ndarray | None:
        """How the camera moved from the previous picture to this one: this camera -> previous camera."""
        source, target = rgbd, self._previous
        found, transform, _ = o3d.pipelines.odometry.compute_rgbd_odometry(
            source, target, self.intrinsic, np.eye(4), self._jacobian, self._option)
        if not found or not step_is_believable(transform):
            return None
        return transform

    def points(self, min_count: int = 1) -> tuple[np.ndarray, np.ndarray]:
        """The map's dots (robot convention, metres) and their colours (0-1 RGB)."""
        points, colours = self.map.points(min_count)
        return to_robot(points), colours / 255

    def path_robot(self) -> np.ndarray:
        return to_robot(np.array(self.path)) if self.path else np.zeros((0, 3))
