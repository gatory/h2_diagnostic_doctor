"""The calibration, straightening and depth maths, with made-up points and pictures (no camera needed).

    uv run --with opencv-python-headless pytest features/stereo_depth/tests
"""

import cv2
import numpy as np
import pytest

from calibration import HEAD_CAMERA, make_rectifier
from depth import compute_depth, depth_at, make_matcher

RELAY_SIZE = (640, 496)


def test_quarter_size_scales_the_lens_but_not_its_curve():
    small = HEAD_CAMERA.scaled_to(RELAY_SIZE)
    assert small.left.fx == pytest.approx(HEAD_CAMERA.left.fx / 4)
    assert small.right.cy == pytest.approx(HEAD_CAMERA.right.cy / 4)
    assert small.left.curve == HEAD_CAMERA.left.curve
    assert small.baseline_m == pytest.approx(0.05979, abs=1e-5)


def test_a_different_shape_is_refused():
    with pytest.raises(ValueError):
        HEAD_CAMERA.scaled_to((640, 480))


def project(lens, points, rotation, translation):
    rvec, _ = cv2.Rodrigues(rotation)
    pixels, _ = cv2.fisheye.projectPoints(points.reshape(-1, 1, 3), rvec, translation,
                                          lens.matrix(), lens.curve_array())
    return pixels


def straightened(lens, pixels, rotation, projection):
    return cv2.fisheye.undistortPoints(pixels, lens.matrix(), lens.curve_array(),
                                       R=rotation, P=projection).reshape(-1, 2)


@pytest.mark.parametrize("distance_m", [0.5, 1.5, 4.0])
def test_a_point_lands_on_the_same_row_and_gives_back_its_distance(distance_m):
    rig = HEAD_CAMERA.scaled_to(RELAY_SIZE)
    rectifier = make_rectifier(rig, RELAY_SIZE, fov_deg=90)
    # points in front of the left eye, spread over the kept view, all at the same depth
    offsets = np.array([[0, 0], [0.4, 0.2], [-0.5, -0.3], [0.3, -0.4]])
    points = np.array([[x * distance_m, y * distance_m, distance_m] for x, y in offsets])

    in_left = project(rig.left, points, np.eye(3), np.zeros(3))
    in_right = project(rig.right, points, rig.rotation, rig.translation_m)
    left = straightened(rig.left, in_left, rectifier.left_rotation, rectifier.left_projection)
    right = straightened(rig.right, in_right, rectifier.right_rotation, rectifier.right_projection)

    assert np.abs(left[:, 1] - right[:, 1]).max() < 0.01          # same row
    disparity = left[:, 0] - right[:, 0]
    assert (disparity > 0).all()                                  # right eye sees it further left
    depths = [rectifier.depth_m(d) for d in disparity]
    # depth along the straightened view's axis, which the 0.4° turn between the eyes tilts slightly
    assert depths == pytest.approx([distance_m] * len(points), rel=0.01)


def test_a_shifted_texture_gives_the_matching_depth():
    rng = np.random.default_rng(0)
    left = rng.integers(0, 255, size=(200, 300, 3), dtype=np.uint8)
    left = cv2.GaussianBlur(left, (3, 3), 0)
    shift_px = 16
    right = np.roll(left, -shift_px, axis=1)                      # everything 16 px further left
    focal_px, baseline_m = 320.0, 0.06

    result = compute_depth(make_matcher(), left, right, focal_px, baseline_m)
    middle = result.depth_m[50:150, 100:250]
    assert np.nanmedian(middle) == pytest.approx(focal_px * baseline_m / shift_px, rel=0.02)


def test_clicked_distance_ignores_holes_and_says_when_there_is_nothing():
    depth = np.full((20, 20), np.nan, dtype=np.float32)
    assert depth_at(depth, 10, 10) is None
    depth[9:12, 9:12] = 2.0
    depth[10, 10] = np.nan
    assert depth_at(depth, 10, 10) == pytest.approx(2.0)
