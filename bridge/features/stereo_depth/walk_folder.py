"""Reading a walk recorded by sync_capture/stereo_record: synced grey pairs with the camera's own timestamps.

NumPy only (cuVSLAM's environment on the Thor has no OpenCV). The folder: walk.json (size, binning, ...),
times.csv (pair, t_ns, eye_gap_us, left_number, right_number) and NNNNNN_left.pgm / NNNNNN_right.pgm.
"""

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np


@dataclass(frozen=True)
class WalkInfo:
    width: int
    height: int
    binning: int                  # pixels averaged per side (2: 2 x 2 into one)
    every: int                    # one pair kept out of this many from the camera
    sensor_size: tuple[int, int]  # the camera's full picture, before binning


@dataclass(frozen=True)
class WalkPair:
    index: int
    t_ns: int                     # left eye's start of frame, Thor hardware clock
    left: np.ndarray              # H x W uint8, grey
    right: np.ndarray


def read_pgm(path: Path) -> np.ndarray:
    """A binary 8-bit PGM (P5), as written by stereo_record: header 'P5\\nW H\\n255\\n', then the pixels."""
    data = Path(path).read_bytes()
    fields, position = [], 0
    while len(fields) < 4:                      # magic, width, height, max value
        while data[position:position + 1].isspace():
            position += 1
        start = position
        while not data[position:position + 1].isspace():
            position += 1
        fields.append(data[start:position])
    position += 1                               # the single whitespace after the max value
    if fields[0] != b"P5" or int(fields[3]) != 255:
        raise ValueError(f"{path} isn't an 8-bit binary PGM")
    width, height = int(fields[1]), int(fields[2])
    return np.frombuffer(data, dtype=np.uint8, count=width * height, offset=position).reshape(height, width)


def read_walk_info(folder: Path) -> WalkInfo:
    meta = json.loads((Path(folder) / "walk.json").read_text())
    return WalkInfo(meta["width"], meta["height"], meta["binning"], meta["every"],
                    (meta["sensor_width"], meta["sensor_height"]))


def read_walk(folder: Path) -> Iterator[WalkPair]:
    """The pairs in recording order. A pair listed in times.csv but missing on disk ends the walk there
    (a recording stopped by a full disk)."""
    folder = Path(folder)
    with open(folder / "times.csv", newline="") as file:
        for row in csv.DictReader(file):
            stem = folder / f"{int(row['pair']):06d}"
            left, right = Path(f"{stem}_left.pgm"), Path(f"{stem}_right.pgm")
            if not (left.exists() and right.exists()):
                return
            yield WalkPair(int(row["pair"]), int(row["t_ns"]), read_pgm(left), read_pgm(right))


def walk_length(folder: Path) -> int:
    with open(Path(folder) / "times.csv", newline="") as file:
        return sum(1 for _ in csv.DictReader(file))
