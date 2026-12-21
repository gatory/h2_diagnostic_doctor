"""The head stereo camera described the way cuVSLAM wants it, as plain numbers (NumPy only).

cuVSLAM's rig frame is the left eye's (OpenCV style: x right, y down, z forward). Each camera gets its own size,
focal length, picture centre, fisheye curve (k1-k4: cuVSLAM's Fisheye model is OpenCV's) and `rig_from_camera`,
where it sits in the rig: the left eye at the origin, the right one ~60 mm to its right.
slam_replay.py turns these into cuVSLAM objects; this part is tested without cuVSLAM.
"""

from dataclasses import dataclass

import numpy as np

from head_camera import HEAD_CAMERA, Lens, StereoRig


@dataclass(frozen=True)
class CameraSpec:
    size: tuple[int, int]
    focal: tuple[float, float]
    principal: tuple[float, float]
    fisheye: tuple[float, float, float, float]
    rotation_xyzw: tuple[float, float, float, float]   # rig_from_camera, quaternion in cuVSLAM's x, y, z, w order
    translation_m: tuple[float, float, float]


def quaternion_xyzw(rotation: np.ndarray) -> tuple[float, float, float, float]:
    """A 3 x 3 rotation matrix as a unit quaternion (x, y, z, w), w >= 0."""
    m = rotation
    trace = np.trace(m)
    if trace > 0:
        s = 2 * np.sqrt(trace + 1)
        w, x, y, z = s / 4, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2 * np.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2])
        w, x, y, z = (m[2, 1] - m[1, 2]) / s, s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = 2 * np.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2])
        w, x, y, z = (m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s
    else:
        s = 2 * np.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1])
        w, x, y, z = (m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4
    quaternion = np.array([x, y, z, w]) / np.linalg.norm([x, y, z, w])
    return tuple(float(v) for v in (quaternion if quaternion[3] >= 0 else -quaternion))


def rotation_from_xyzw(quaternion) -> np.ndarray:
    x, y, z, w = quaternion
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _spec(lens: Lens, size: tuple[int, int], rotation: np.ndarray, position_m: np.ndarray) -> CameraSpec:
    return CameraSpec(size, (lens.fx, lens.fy), (lens.cx, lens.cy), tuple(lens.curve),
                      quaternion_xyzw(rotation), tuple(float(v) for v in position_m))


def camera_specs(rig: StereoRig) -> tuple[CameraSpec, CameraSpec]:
    """Left eye = the rig's origin; the right eye placed with the calibration's rotation and offset."""
    right_rotation, right_position = rig.right_eye_in_left()
    return (_spec(rig.left, rig.size, np.eye(3), np.zeros(3)),
            _spec(rig.right, rig.size, right_rotation, right_position))


def rig_for_walk(sensor_size: tuple[int, int], binning: int) -> StereoRig:
    """The calibration for a recorded walk's pictures; refuses a camera it isn't for."""
    if tuple(sensor_size) != HEAD_CAMERA.size:
        raise ValueError(f"walk recorded at {sensor_size}, the calibration is for {HEAD_CAMERA.size}")
    return HEAD_CAMERA.binned(binning) if binning > 1 else HEAD_CAMERA
