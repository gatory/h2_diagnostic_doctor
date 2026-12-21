"""The head stereo camera's factory calibration, as plain numbers (NumPy only, no OpenCV).

Values read from the camera's own memory chip on 2026-12-17 (docs/CAMERAS.md, "Calibration").
They are for the full 2560 x 1984 picture; `scaled_to()` gives them for a resized picture (such as
the relay's 640 x 496), `binned()` for one whose pixels were averaged in blocks (stereo_record's
1280 x 992). Kept apart from calibration.py so cuVSLAM's environment, which has no OpenCV, can use it.
"""

from dataclasses import dataclass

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

    def binned(self, block: int) -> "Lens":
        """For a picture whose pixels were averaged block x block. Pixel centres sit at whole numbers (OpenCV,
        cuVSLAM), so new pixel 0 covers old 0 .. block-1 and its centre is old (block - 1) / 2."""
        offset = (block - 1) / 2
        return Lens(self.fx / block, self.fy / block, (self.cx - offset) / block, (self.cy - offset) / block,
                    self.curve)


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

    def binned(self, block: int) -> "StereoRig":
        size = (self.size[0] // block, self.size[1] // block)
        return StereoRig(size, self.left.binned(block), self.right.binned(block), self.rotation, self.translation_m)

    def right_eye_in_left(self) -> tuple[np.ndarray, np.ndarray]:
        """Where the right eye sits seen from the left one: (rotation, position in metres), so that a point X in the
        right eye's frame is rotation @ X + position in the left's. The inverse of (rotation, translation_m)."""
        rotation = self.rotation.T
        return rotation, -rotation @ self.translation_m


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
