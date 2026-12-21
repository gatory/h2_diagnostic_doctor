"""The live map's parts with made-up pictures: the camera's motion, the map, a recorded walk (no camera needed).

    uv run --with opencv-python-headless --with open3d --with pytest pytest features/stereo_depth/tests
"""

import cv2
import numpy as np
import pytest

from pair_files import PairWriter, read_pairs

o3d = pytest.importorskip("open3d")
from mapping import Mapper, step_is_believable, to_robot  # noqa: E402  (needs open3d)

WIDTH, HEIGHT, FOCAL_PX = 320, 240, 160.0
WALL_M = 2.0
BORDER_PX = 24


def textured_wall(seed: int = 0) -> np.ndarray:
    """A wall covered in blobs, wider than the picture so it can slide sideways."""
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 255, size=(HEIGHT, WIDTH + 2 * BORDER_PX, 3), dtype=np.uint8)
    return cv2.GaussianBlur(noise, (7, 7), 0)


def view(wall: np.ndarray, camera_right_m: float) -> tuple[np.ndarray, np.ndarray]:
    """The wall seen from a camera moved this far to the right: the wall slides left in the picture."""
    shift_px = int(round(FOCAL_PX * camera_right_m / WALL_M))
    picture = np.ascontiguousarray(wall[:, BORDER_PX + shift_px:BORDER_PX + shift_px + WIDTH])
    depth = np.full((HEIGHT, WIDTH), WALL_M, dtype=np.float32)
    return picture, depth


def test_a_camera_moved_sideways_is_followed():
    wall = textured_wall()
    mapper = Mapper((WIDTH, HEIGHT), FOCAL_PX)
    for right_m in (0.0, 0.05, 0.10):           # 4 px of slide each time
        step = mapper.add(*view(wall, right_m))
        assert step.added
    x, y, z = mapper.pose[:3, 3]
    assert x == pytest.approx(0.10, abs=0.02)     # OpenCV frame: x right
    assert abs(y) < 0.02 and abs(z) < 0.02


def test_the_map_has_the_wall_ahead_in_robot_terms():
    mapper = Mapper((WIDTH, HEIGHT), FOCAL_PX, still=True)
    for _ in range(3):
        mapper.add(*view(textured_wall(), 0.0))
    points, colours = mapper.points()
    assert len(points) > 1000 and colours.shape == points.shape
    assert np.median(points[:, 0]) == pytest.approx(WALL_M, abs=0.05)    # x forward
    assert np.allclose(mapper.path_robot(), 0.0)                           # --still never moves the camera


def test_a_picture_odometry_cannot_place_is_skipped_not_added():
    mapper = Mapper((WIDTH, HEIGHT), FOCAL_PX)
    mapper.add(*view(textured_wall(0), 0.0))
    blank = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    step = mapper.add(blank, np.full((HEIGHT, WIDTH), np.nan, dtype=np.float32))
    assert step.lost and not step.added
    assert len(mapper.path) == 1


def test_big_jumps_are_not_believed():
    small, jump, turn = np.eye(4), np.eye(4), np.eye(4)
    small[:3, 3] = (0.05, 0, 0)
    jump[:3, 3] = (1.0, 0, 0)
    turn[:3, :3] = cv2.Rodrigues(np.array([0, np.radians(45), 0]))[0]
    assert step_is_believable(small)
    assert not step_is_believable(jump) and not step_is_believable(turn)


def test_robot_convention_is_forward_left_up():
    ahead, right_of_camera, below_camera = [0, 0, 1], [1, 0, 0], [0, 1, 0]
    assert to_robot(np.array([ahead, right_of_camera, below_camera])).tolist() == [[1, 0, 0], [0, -1, 0], [0, 0, -1]]


def test_a_recorded_walk_reads_back_in_order(tmp_path):
    writer = PairWriter(tmp_path / "walk")
    for number in range(3):
        picture = np.full((40, 60, 3), 50 * number, dtype=np.uint8)
        writer.write(picture, picture, t_s=0.1 * number, eye_gap_ms=3.0)
    writer.close()
    back = list(read_pairs(tmp_path / "walk"))
    assert [t for _, _, t in back] == pytest.approx([0.0, 0.1, 0.2])
    assert [int(left.mean()) for left, _, _ in back] == pytest.approx([0, 50, 100], abs=2)
