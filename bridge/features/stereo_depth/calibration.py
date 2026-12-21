"""The head stereo camera's factory calibration, and the maps that straighten its pictures.

The numbers themselves (read from the camera's chip) are in head_camera.py, which needs no OpenCV.

Straightening ("rectifying") turns the two curved fisheye pictures into two flat ones whose rows
match: a point seen by both eyes lands on the same row in both, and only its column differs. That
column difference (the disparity) is what depth is worked out from.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from head_camera import HEAD_CAMERA, Lens, StereoRig  # noqa: F401  (others import HEAD_CAMERA from here)


@dataclass(frozen=True)
class Rectifier:
    """Everything needed to straighten a pair and turn disparity into distance."""

    size: tuple[int, int]          # of the straightened pictures
    focal_px: float                # of the straightened pictures, the same for both eyes
    baseline_m: float
    left_maps: tuple[np.ndarray, np.ndarray]
    right_maps: tuple[np.ndarray, np.ndarray]
    left_rotation: np.ndarray      # from the left eye's view to the straightened one
    left_projection: np.ndarray    # 3 x 4, the straightened left camera
    right_rotation: np.ndarray
    right_projection: np.ndarray

    def straighten(self, left_image: np.ndarray, right_image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (cv2.remap(left_image, *self.left_maps, cv2.INTER_LINEAR),
                cv2.remap(right_image, *self.right_maps, cv2.INTER_LINEAR))

    def depth_m(self, disparity_px: float) -> float:
        return self.focal_px * self.baseline_m / disparity_px


def make_rectifier(rig: StereoRig, out_size: tuple[int, int], fov_deg: float) -> Rectifier:
    """Straightened pictures of `out_size`, showing `fov_deg` horizontally.

    A flat picture can't hold a 140° fisheye view (the edges would stretch to infinity), so we
    choose how much of it to keep: wider shows more, narrower gives each pixel more detail.
    """
    left_rotation, right_rotation, *_ = cv2.fisheye.stereoRectify(
        rig.left.matrix(), rig.left.curve_array(), rig.right.matrix(), rig.right.curve_array(),
        rig.size, rig.rotation, rig.translation_m, flags=cv2.CALIB_ZERO_DISPARITY)

    width, height = out_size
    focal_px = (width / 2) / np.tan(np.radians(fov_deg) / 2)
    left_projection = np.array([[focal_px, 0, width / 2, 0],
                                [0, focal_px, height / 2, 0],
                                [0, 0, 1, 0]], dtype=np.float64)
    right_projection = left_projection.copy()
    right_projection[0, 3] = -focal_px * rig.baseline_m

    def maps(lens: Lens, rotation: np.ndarray, projection: np.ndarray):
        return cv2.fisheye.initUndistortRectifyMap(
            lens.matrix(), lens.curve_array(), rotation, projection[:, :3], out_size, cv2.CV_16SC2)

    return Rectifier(
        size=out_size,
        focal_px=float(focal_px),
        baseline_m=rig.baseline_m,
        left_maps=maps(rig.left, left_rotation, left_projection),
        right_maps=maps(rig.right, right_rotation, right_projection),
        left_rotation=left_rotation,
        left_projection=left_projection,
        right_rotation=right_rotation,
        right_projection=right_projection,
    )
