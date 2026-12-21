"""A map of small cubes that keeps the average position and colour of every dot that fell in each (NumPy only).

Used by the live map (mapping.py, which adds Open3D's odometry) and by slam_map.py (cuVSLAM's poses), so it
has no Open3D: slam_map runs on the Thor without it. Also the one turn between OpenCV's camera frame and the robot's.
"""

import numpy as np

VOXEL_M = 0.02                   # size of one map cube

# (x right, y down, z forward) -> (x forward, y left, z up)
OPENCV_TO_ROBOT = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]], dtype=np.float64)


def to_robot(points: np.ndarray) -> np.ndarray:
    return points @ OPENCV_TO_ROBOT.T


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
