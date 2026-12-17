"""Pictures from the camera relay (bridge/camera_relay/relay.py): one reader per eye, newest picture kept.

Each eye is a separate MJPEG stream, so the two pictures of a "pair" are just the newest from each,
not taken at the same instant: the gap printed is between their *arrival* times, which also
includes the network. Fine for a still scene; a moving one needs synced capture (see the backlog).
"""

import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

HEAD_LEFT = "head/0"
HEAD_RIGHT = "head/1"


@dataclass(frozen=True)
class Picture:
    image: np.ndarray
    arrived_s: float      # time.monotonic() when it came in


class EyeReader:
    """Reads one relay stream in a background thread and keeps only the newest picture."""

    def __init__(self, url: str):
        self.url = url
        self._newest: Picture | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.error: str | None = None
        self._thread = threading.Thread(target=self._run, name=f"eye {url}", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        stream = cv2.VideoCapture(self.url)
        if not stream.isOpened():
            self.error = f"can't open {self.url}"
            return
        while not self._stop.is_set():
            ok, image = stream.read()
            if not ok:
                self.error = f"{self.url} stopped sending"
                break
            with self._lock:
                self._newest = Picture(image, time.monotonic())
        stream.release()

    def newest(self) -> Picture | None:
        with self._lock:
            return self._newest

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)


class RelayPair:
    """Both head eyes from one relay."""

    def __init__(self, relay_url: str):
        base = relay_url.rstrip("/")
        self.left = EyeReader(f"{base}/{HEAD_LEFT}")
        self.right = EyeReader(f"{base}/{HEAD_RIGHT}")

    def newest(self) -> tuple[Picture, Picture] | None:
        left, right = self.left.newest(), self.right.newest()
        if left is None or right is None:
            return None
        return left, right

    def error(self) -> str | None:
        return self.left.error or self.right.error

    def close(self) -> None:
        self.left.close()
        self.right.close()
