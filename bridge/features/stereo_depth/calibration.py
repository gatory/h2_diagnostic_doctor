"""The head stereo camera's factory calibration, and the maps that straighten its pictures.

Values read from the camera's own memory chip on 2026-12-17 (docs/CAMERAS.md, "Calibration").
They are for the full 2560 x 1984 picture; `scaled_to()` gives them for a smaller one, such as
the relay's 640 x 496 (a quarter: the same view, fewer pixels).

Straightening ("rectifying") turns the two curved fisheye pictures into two flat ones whose rows
match: a point seen by both eyes lands on the same row in both, and only its column differs. That
column difference (the disparity) is what depth is worked out from.
"""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Lens:
    """One eye's intrinsics: focal lengths and picture centre in pixels, fisheye (kb4) curve k1..k4."""

    fx: float
    fy: float
    cx: float
    cy: float
    curve: tuple[float, float, float, float]

    def matrix(self) -> np.ndarray:
        return np.array([[self.fx, 0, self.cx], [0, self.fy, self.cy], [0, 0, 1]], dtype=np.float64)

    def curve_array(self) -> np.ndarray:
        return np.array(self.curve, dtype=np.float64)

    def scaled(self, factor: float) -> "Lens":
        # The curve is in angles, so it doesn't change with the picture's size.
        return Lens(self.fx * factor, self.fy * factor, self.cx * factor, self.cy * factor, self.curve)


@dataclass(frozen=True)
class StereoRig:
    """Both eyes, the picture size their numbers are for, and where the right eye sits.

    OpenCV's convention: a point X seen from the left eye is at R @ X + T from the right eye.
    T is in metres.
    """

    size: tuple[int, int]
    left: Lens
    right: Lens
    rotation: np.ndarray
    translation_m: np.ndarray

    @property
    def baseline_m(self) -> float:
        return float(np.linalg.norm(self.translation_m))

    def scaled_to(self, size: tuple[int, int]) -> "StereoRig":
        factor = size[0] / self.size[0]
        if abs(size[1] / self.size[1] - factor) > 1e-3:
            raise ValueError(f"{size} isn't the same shape as {self.size}")
        return StereoRig(size, self.left.scaled(factor), self.right.scaled(factor),
                         self.rotation, self.translation_m)


HEAD_CAMERA = StereoRig(
    size=(2560, 1984),
    left=Lens(1186.758353, 1186.636404, 1243.490212, 957.9500129,
              (-0.0708877624, -0.0104564867, 0.0095835798, -0.0037813426)),
    right=Lens(1185.872347, 1185.730215, 1269.612672, 952.8039875,
               (-0.070849296, -0.0097848991, 0.0080851688, -0.0027552656)),
    rotation=np.array([[0.9999840064, -0.0003137094, 0.0056469877],
                       [0.0003328127, 0.9999942246, -0.0033822953],
                       [-0.005645894, 0.0033841205, 0.9999783356]]),
    translation_m=np.array([-59.78056947, -0.8100003626, 0.3999957379]) / 1000,
)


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
