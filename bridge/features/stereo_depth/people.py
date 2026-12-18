"""People in the straightened left picture (YOLOX-tiny, on the CPU) and how far each one is.

The detector runs on the straightened picture, not the fisheye one, so its boxes line up with the
depth picture pixel for pixel. A person's distance is the median depth over their torso (the middle of
the box), which leaves out the background showing around their arms and head.

Same model as socialize mode (Apache-2.0, from Megvii's YOLOX releases); keeps no pictures and can't
tell who anyone is.
"""

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

MODEL_PATH = Path(__file__).resolve().parents[1] / "socialize" / "models" / "yolox_tiny.onnx"
MODEL_URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx"
MIN_SCORE = 0.5
SAME_PERSON_OVERLAP = 0.45       # boxes overlapping more than this are one person seen twice
STRIDES = (8, 16, 32)
PADDING_GREY = 114
PERSON_CLASS = 0
# The torso: the middle half of the box across, from 20% to 60% of the way down.
TORSO_ACROSS = (0.25, 0.75)
TORSO_DOWN = (0.20, 0.60)
MIN_TORSO_MATCHES = 20           # fewer matched pixels than this: no distance


@dataclass(frozen=True)
class Person:
    box: tuple[int, int, int, int]   # x, y, width, height in the straightened picture
    score: float
    distance_m: float | None         # straight ahead from the camera, None if the torso didn't match
    bearing_deg: float | None        # positive = to the robot's left


class PersonDetector:
    def __init__(self, model_path: Path = MODEL_PATH):
        try:
            import onnxruntime
        except ImportError:
            raise RuntimeError("needs onnxruntime: add `--with onnxruntime` to the uv run command") from None
        if not model_path.exists():
            raise RuntimeError(f"no model at {model_path}; download it:\n  curl -fL -o {model_path} {MODEL_URL}")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = onnxruntime.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        model_input = self.session.get_inputs()[0]
        self._input_name = model_input.name
        self._size = model_input.shape[2]
        self._grid, self._strides = make_grid(self._size)

    def find(self, picture_bgr: np.ndarray) -> list[tuple[tuple[int, int, int, int], float]]:
        """Each person's box (x, y, width, height) and score, in the picture's own pixels."""
        height, width = picture_bgr.shape[:2]
        scale = self._size / max(width, height)
        canvas = np.full((self._size, self._size, 3), PADDING_GREY, np.float32)
        canvas[:round(height * scale), :round(width * scale)] = cv2.resize(
            picture_bgr, (round(width * scale), round(height * scale)))
        rows = self.session.run(None, {self._input_name: canvas.transpose(2, 0, 1)[None]})[0][0]
        return decode_people(rows, self._grid, self._strides, scale)


def make_grid(size: int) -> tuple[np.ndarray, np.ndarray]:
    """The cell each of YOLOX's output rows belongs to, and that cell's size in pixels."""
    cells, strides = [], []
    for stride in STRIDES:
        count = size // stride
        ys, xs = np.mgrid[0:count, 0:count]
        cells.append(np.stack([xs.ravel(), ys.ravel()], axis=1))
        strides.append(np.full(count * count, stride))
    return np.concatenate(cells).astype(np.float32), np.concatenate(strides).astype(np.float32)


def decode_people(rows: np.ndarray, grid: np.ndarray, strides: np.ndarray,
                  scale: float) -> list[tuple[tuple[int, int, int, int], float]]:
    """YOLOX's raw rows -> person boxes in the original picture's pixels, duplicates removed.

    Each row: centre x, centre y (in cells, from the row's own cell), log width, log height
    (in cells), how sure it's an object, then one score per class.
    """
    scores = rows[:, 4] * rows[:, 5 + PERSON_CLASS]
    keep = scores >= MIN_SCORE
    if not keep.any():
        return []
    centres = (rows[keep, :2] + grid[keep]) * strides[keep, None] / scale
    sizes = np.exp(rows[keep, 2:4]) * strides[keep, None] / scale
    corners = centres - sizes / 2
    boxes = [tuple(int(round(v)) for v in (*corner, *size)) for corner, size in zip(corners, sizes)]
    kept_scores = [float(s) for s in scores[keep]]
    chosen = cv2.dnn.NMSBoxes(boxes, kept_scores, MIN_SCORE, SAME_PERSON_OVERLAP)
    return [(boxes[i], kept_scores[i]) for i in np.array(chosen).ravel()]


def torso_distance_m(depth_m: np.ndarray, box: tuple[int, int, int, int]) -> float | None:
    x, y, width, height = box
    left, right = (int(x + width * share) for share in TORSO_ACROSS)
    top, bottom = (int(y + height * share) for share in TORSO_DOWN)
    patch = depth_m[max(0, top):max(0, bottom), max(0, left):max(0, right)]
    found = patch[~np.isnan(patch)]
    return float(np.median(found)) if found.size >= MIN_TORSO_MATCHES else None


def bearing_deg(box: tuple[int, int, int, int], focal_px: float, centre_x: float) -> float:
    """How far left of straight ahead the box's centre is (the straightened picture is a plain pinhole view)."""
    x, _, width, _ = box
    return math.degrees(math.atan2(centre_x - (x + width / 2), focal_px))


def measure_people(found, depth_m: np.ndarray, focal_px: float, centre_x: float) -> list[Person]:
    people = []
    for box, score in found:
        distance = torso_distance_m(depth_m, box)
        people.append(Person(box, score, distance, bearing_deg(box, focal_px, centre_x)))
    return sorted(people, key=lambda p: p.distance_m if p.distance_m is not None else math.inf)
