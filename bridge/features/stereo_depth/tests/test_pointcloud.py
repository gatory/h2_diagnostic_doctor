"""Depth picture -> 3D dots, and the .ply file, with made-up depths (no camera needed).

    uv run --with opencv-python-headless --with pytest pytest features/stereo_depth/tests
"""

import numpy as np
import pytest

from pointcloud import cloud_from_depth, read_ply, write_ply

WIDTH, HEIGHT, FOCAL_PX = 64, 48, 32.0


def wall(distance_m: float) -> np.ndarray:
    return np.full((HEIGHT, WIDTH), distance_m, dtype=np.float32)


def grey_picture() -> np.ndarray:
    return np.full((HEIGHT, WIDTH, 3), 128, dtype=np.uint8)


def test_a_flat_wall_ahead_gives_dots_all_at_its_distance():
    cloud = cloud_from_depth(wall(2.0), grey_picture(), FOCAL_PX)
    assert len(cloud) == WIDTH * HEIGHT
    assert cloud.points_m[:, 0] == pytest.approx(2.0)                 # x forward


def test_the_picture_centre_is_straight_ahead_and_its_edges_spread_with_the_view():
    cloud = cloud_from_depth(wall(2.0), grey_picture(), FOCAL_PX)
    left, up = cloud.points_m[:, 1], cloud.points_m[:, 2]
    # half the picture's width away from the centre at focal 32 px is 32 / 32 = 1 x the distance: 45° each side
    assert left.max() == pytest.approx(2.0)
    assert left.min() == pytest.approx(-2.0 * (WIDTH / 2 - 1) / (WIDTH / 2))
    assert up.max() == pytest.approx(2.0 * (HEIGHT / 2) / FOCAL_PX)


def test_left_and_up_follow_the_robot_not_the_picture():
    depth = np.full((HEIGHT, WIDTH), np.nan, dtype=np.float32)
    depth[0, 0] = 1.0                                                 # the picture's top-left corner
    cloud = cloud_from_depth(depth, grey_picture(), FOCAL_PX)
    forward, left, up = cloud.points_m[0]
    assert (forward, left > 0, up > 0) == (1.0, True, True)          # robot's left, above the middle


def test_holes_and_dots_out_of_range_are_dropped():
    depth = wall(2.0)
    depth[0, :] = np.nan
    depth[1, :] = 0.1          # nearer than the matching can see
    depth[2, :] = 50.0         # too far to trust
    cloud = cloud_from_depth(depth, grey_picture(), FOCAL_PX)
    assert len(cloud) == WIDTH * (HEIGHT - 3)


def test_colours_come_from_the_left_eye_in_rgb():
    picture = grey_picture()
    picture[:, :] = (255, 0, 0)                                        # blue, in OpenCV's BGR
    cloud = cloud_from_depth(wall(1.0), picture, FOCAL_PX)
    assert tuple(cloud.colours_rgb[0]) == (0, 0, 255)


def test_the_ply_file_reads_back_the_same_dots(tmp_path):
    rng = np.random.default_rng(0)
    depth = rng.uniform(0.5, 4.0, size=(HEIGHT, WIDTH)).astype(np.float32)
    picture = rng.integers(0, 255, size=(HEIGHT, WIDTH, 3), dtype=np.uint8)
    cloud = cloud_from_depth(depth, picture, FOCAL_PX)
    path = tmp_path / "cloud.ply"
    write_ply(path, cloud)
    back = read_ply(path)
    assert np.array_equal(back.points_m, cloud.points_m)
    assert np.array_equal(back.colours_rgb, cloud.colours_rgb)
    assert path.read_bytes().startswith(b"ply\nformat binary_little_endian 1.0\nelement vertex 3072\n")
