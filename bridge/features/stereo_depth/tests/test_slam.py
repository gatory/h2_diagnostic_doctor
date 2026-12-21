"""The walk reader, the camera rig as cuVSLAM gets it, and the replay's pose handling (no cuVSLAM, no camera).

    uv run --with opencv-python-headless --with open3d --with pytest pytest features/stereo_depth/tests
"""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from head_camera import HEAD_CAMERA
from slam_replay import describe, pose_parts
from slam_rig import camera_specs, quaternion_xyzw, rig_for_walk, rotation_from_xyzw
from walk_folder import read_pgm, read_walk, read_walk_info, walk_length


def write_walk(folder, pairs, size=(8, 6)):
    """A walk folder as stereo_record writes it."""
    folder.mkdir()
    width, height = size
    (folder / "walk.json").write_text(json.dumps({"width": width, "height": height, "binning": 2, "every": 3,
                                                   "sensor_width": 2560, "sensor_height": 1984}))
    lines = ["pair,t_ns,eye_gap_us,left_number,right_number"]
    for index in range(pairs):
        for eye, value in (("left", 10 * index), ("right", 10 * index + 5)):
            pixels = np.full((height, width), value, dtype=np.uint8)
            (folder / f"{index:06d}_{eye}.pgm").write_bytes(f"P5\n{width} {height}\n255\n".encode() + pixels.tobytes())
        lines.append(f"{index},{1_000_000 + 100_000_000 * index},6.0,{3 * index + 1},{3 * index + 1}")
    (folder / "times.csv").write_text("\n".join(lines) + "\n")


def test_a_walk_reads_back_in_order_with_its_times(tmp_path):
    write_walk(tmp_path / "walk", pairs=3)
    info = read_walk_info(tmp_path / "walk")
    assert (info.width, info.height, info.binning, info.sensor_size) == (8, 6, 2, (2560, 1984))
    pairs = list(read_walk(tmp_path / "walk"))
    assert [p.t_ns for p in pairs] == [1_000_000, 101_000_000, 201_000_000]
    assert pairs[2].left.shape == (6, 8) and pairs[2].left[0, 0] == 20 and pairs[2].right[0, 0] == 25
    assert walk_length(tmp_path / "walk") == 3


def test_a_walk_cut_short_by_a_full_disk_ends_at_the_last_whole_pair(tmp_path):
    write_walk(tmp_path / "walk", pairs=3)
    (tmp_path / "walk" / "000001_right.pgm").unlink()
    assert len(list(read_walk(tmp_path / "walk"))) == 1


def test_pgm_with_a_comment_free_header_is_read_exactly(tmp_path):
    pixels = np.arange(12, dtype=np.uint8).reshape(3, 4)
    (tmp_path / "x.pgm").write_bytes(b"P5\n4 3\n255\n" + pixels.tobytes())
    assert np.array_equal(read_pgm(tmp_path / "x.pgm"), pixels)


def test_binning_halves_focal_and_moves_the_centre_by_a_quarter_pixel():
    binned = HEAD_CAMERA.binned(2)
    assert binned.size == (1280, 992)
    assert binned.left.fx == pytest.approx(HEAD_CAMERA.left.fx / 2)
    # old pixels 0 and 1 become new pixel 0, centred on old 0.5
    assert binned.left.cx == pytest.approx((HEAD_CAMERA.left.cx - 0.5) / 2)
    assert binned.baseline_m == HEAD_CAMERA.baseline_m


def test_the_right_eye_sits_60_mm_to_the_right_of_the_left_one():
    left, right = camera_specs(HEAD_CAMERA)
    assert left.translation_m == (0.0, 0.0, 0.0) and left.rotation_xyzw == (0.0, 0.0, 0.0, 1.0)
    x, y, z = right.translation_m
    assert x == pytest.approx(0.0598, abs=0.0005)              # OpenCV x = right
    assert abs(y) < 0.002 and abs(z) < 0.002
    # and the rotation sends right-eye points back to where the calibration says (X_right = R X_left + T)
    point_left = np.array([0.3, -0.2, 2.0])
    point_right = HEAD_CAMERA.rotation @ point_left + HEAD_CAMERA.translation_m
    back = rotation_from_xyzw(right.rotation_xyzw) @ point_right + np.array(right.translation_m)
    assert back == pytest.approx(point_left, abs=1e-9)


@pytest.mark.parametrize("axis_angle", [(0, 0, 0.3), (0.2, -0.5, 0.1), (3.0, 0, 0), (0, 2.9, 0.4)])
def test_quaternions_round_trip(axis_angle):
    import cv2
    rotation = cv2.Rodrigues(np.array(axis_angle, dtype=np.float64))[0]
    q = quaternion_xyzw(rotation)
    assert np.linalg.norm(q) == pytest.approx(1.0) and q[3] >= 0
    assert rotation_from_xyzw(q) == pytest.approx(rotation, abs=1e-9)


def test_a_walk_from_another_camera_is_refused():
    with pytest.raises(ValueError):
        rig_for_walk((1920, 1080), 1)


def test_poses_turn_into_the_robots_convention():
    ahead = SimpleNamespace(translation=[0.1, 0.2, 1.0], rotation=[0, 0, 0, 1])     # OpenCV: right, down, forward
    position, rotation = pose_parts(SimpleNamespace(pose=ahead))
    assert position.tolist() == [1.0, -0.1, -0.2]                                    # forward, left, up
    assert pose_parts(None) is None and pose_parts(SimpleNamespace(pose=None)) is None


def test_the_summary_measures_the_path_and_how_far_from_the_start_it_ends():
    square = [np.array(p, dtype=float) for p in ([0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0.1, 0])]
    text = describe(square, tracked=5, total=6, seconds=0.6)
    assert "followed 5 of 6 pairs (83 %)" in text
    assert "3.90 m long" in text and "ends 0.10 m from where it started" in text


def test_dots_are_placed_through_the_straightening_and_the_pose(tmp_path):
    from slam_map import place, read_path
    import cv2
    turn = cv2.Rodrigues(np.array([0.0, 0.1, 0.0]))[0]          # straightening turned the view a little
    ahead_in_eye = np.array([[0.0, 0.0, 2.0]])                  # 2 m straight ahead of the eye
    in_straightened = ahead_in_eye @ turn.T                     # how the straightened view sees it
    # camera moved 1 m forward (OpenCV z), no turn: the dot lands 3 m ahead of the start
    assert place(in_straightened, turn, np.eye(3), np.array([0.0, 0.0, 1.0])) == pytest.approx(np.array([[0, 0, 3.0]]))
    # the path file round trip: slam_replay writes forward/left/up, read_path gives OpenCV back
    (tmp_path / "p.csv").write_text("t_ns,tracked,forward_m,left_m,up_m,qx,qy,qz,qw\n"
                                    "5,1,1.0,0.5,0.2,0,0,0,1\n6,0,,,,,,,\n")
    poses = read_path(tmp_path / "p.csv")
    assert list(poses) == [5]
    assert poses[5][1] == pytest.approx([-0.5, -0.2, 1.0])       # right, down, forward
