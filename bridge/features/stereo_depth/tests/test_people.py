"""People's boxes and distances, with made-up detector output and depth (no model or camera needed).

    uv run --with opencv-python-headless --with pytest pytest features/stereo_depth/tests
"""

import math

import numpy as np
import pytest

from people import PERSON_CLASS, bearing_deg, decode_people, make_grid, measure_people, torso_distance_m

MODEL_SIZE = 416   # YOLOX-tiny's input
CLASSES = 80


def fake_rows(grid, strides, people):
    """Detector output with nothing in it except the given (cell index, centre offset, size in cells) people."""
    rows = np.zeros((len(grid), 5 + CLASSES), dtype=np.float32)
    rows[:, 2:4] = -5                       # tiny boxes everywhere else
    for index, size_cells in people:
        rows[index, 0:2] = 0.5             # centre in the middle of its cell
        rows[index, 2:4] = np.log(size_cells)
        rows[index, 4] = 0.9
        rows[index, 5 + PERSON_CLASS] = 0.9
    return rows


def test_a_person_row_becomes_a_box_in_the_original_pictures_pixels():
    grid, strides = make_grid(MODEL_SIZE)
    # the stride-16 cells start after the 52 x 52 stride-8 ones; pick cell (10, 8) of that 26 x 26 grid
    index = 52 * 52 + 8 * 26 + 10
    rows = fake_rows(grid, strides, [(index, (4, 10))])
    scale = MODEL_SIZE / 640                # a 640-wide picture was shrunk to fit
    [(box, score)] = decode_people(rows, grid, strides, scale)
    x, y, width, height = box
    assert score == pytest.approx(0.81)
    assert (x + width / 2) == pytest.approx(10.5 * 16 / scale, abs=1)
    assert (y + height / 2) == pytest.approx(8.5 * 16 / scale, abs=1)
    assert (width, height) == pytest.approx((4 * 16 / scale, 10 * 16 / scale), abs=1)


def test_the_same_person_found_twice_is_kept_once():
    grid, strides = make_grid(MODEL_SIZE)
    index = 52 * 52 + 8 * 26 + 10
    rows = fake_rows(grid, strides, [(index, (4, 10)), (index + 1, (4, 10))])   # next cell: mostly overlapping
    assert len(decode_people(rows, grid, strides, 1.0)) == 1


def test_nobody_gives_no_boxes():
    grid, strides = make_grid(MODEL_SIZE)
    assert decode_people(fake_rows(grid, strides, []), grid, strides, 1.0) == []


def test_distance_comes_from_the_torso_not_the_background():
    depth = np.full((200, 200), 6.0, dtype=np.float32)     # far wall
    box = (50, 20, 60, 160)                                 # x, y, width, height
    depth[20:180, 65:95] = 1.8                              # the body, narrower than the box
    assert torso_distance_m(depth, box) == pytest.approx(1.8)


def test_no_distance_when_the_torso_matched_nothing():
    depth = np.full((200, 200), np.nan, dtype=np.float32)
    assert torso_distance_m(depth, (50, 20, 60, 160)) is None


def test_bearing_is_positive_to_the_left_and_zero_straight_ahead():
    focal, centre = 320.0, 320.0
    assert bearing_deg((300, 0, 40, 100), focal, centre) == pytest.approx(0)
    assert bearing_deg((0, 0, 40, 100), focal, centre) == pytest.approx(math.degrees(math.atan2(300, 320)))
    assert bearing_deg((600, 0, 40, 100), focal, centre) < 0


def test_nearest_person_first_and_unknown_distances_last():
    depth = np.full((200, 300), np.nan, dtype=np.float32)
    depth[:, 0:100] = 3.0
    depth[:, 100:200] = 1.5
    found = [((0, 0, 100, 200), 0.9), ((200, 0, 100, 200), 0.9), ((100, 0, 100, 200), 0.9)]
    people = measure_people(found, depth, 320.0, 150.0)
    assert [p.distance_m for p in people] == [pytest.approx(1.5), pytest.approx(3.0), None]
