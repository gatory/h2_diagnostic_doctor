"""Saving a walk's picture pairs to a folder, and reading them back in order, to rebuild a map at the desk.

One folder per walk: `NNNNNN_left.jpg`, `NNNNNN_right.jpg` per pair, and `times.csv` (pair number, seconds since the
walk started, the gap between the two eyes' arrival in ms). Raw fisheye pictures, so a later calibration or a
better matcher can be tried on the same walk.
"""

import csv
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

JPEG_QUALITY = 95


class PairWriter:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=False)
        self._times = open(folder / "times.csv", "w", newline="")
        self._csv = csv.writer(self._times)
        self._csv.writerow(["pair", "t_s", "eye_gap_ms"])
        self.count = 0

    def write(self, left: np.ndarray, right: np.ndarray, t_s: float, eye_gap_ms: float) -> None:
        stem = self.folder / f"{self.count:06d}"
        cv2.imwrite(f"{stem}_left.jpg", left, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        cv2.imwrite(f"{stem}_right.jpg", right, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        self._csv.writerow([self.count, f"{t_s:.3f}", f"{eye_gap_ms:.1f}"])
        self._times.flush()
        self.count += 1

    def close(self) -> None:
        self._times.close()


def read_pairs(folder: Path) -> Iterator[tuple[np.ndarray, np.ndarray, float]]:
    """(left, right, t_s) in the order they were saved."""
    with open(Path(folder) / "times.csv", newline="") as file:
        for row in csv.DictReader(file):
            stem = Path(folder) / f"{int(row['pair']):06d}"
            left, right = cv2.imread(f"{stem}_left.jpg"), cv2.imread(f"{stem}_right.jpg")
            if left is None or right is None:
                raise FileNotFoundError(f"pair {row['pair']} is missing in {folder}")
            yield left, right, float(row["t_s"])
