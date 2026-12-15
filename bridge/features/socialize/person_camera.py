"""Eyes: the head camera (from the camera relay) and a person detector (YOLOX, on the CPU).

Keeps no pictures and can't tell who someone is, only how tall the tallest person in view is.
Run directly, it prints that height, to choose near_height in config.toml:

    uv run python features/socialize/person_camera.py
    uv run python features/socialize/person_camera.py --url http://192.168.123.164:8090/head/0
"""

import argparse
import http.client
import io
import threading
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from presence import Presence

MODEL_PATH = Path(__file__).resolve().parent / "models" / "yolox_tiny.onnx"
DEFAULT_URL = "http://127.0.0.1:8090/head/0"
MIN_SCORE = 0.5
STREAM_TIMEOUT_S = 12.0  # the relay may take 8 s to start a camera
RETRY_S = 5.0
PERSON_CLASS = 0
STRIDES = (8, 16, 32)
PADDING_GREY = 114


class PersonDetector:
    def __init__(self, model_path: Path = MODEL_PATH):
        try:
            import onnxruntime
            import PIL.Image
        except ImportError:
            raise RuntimeError("the person detector isn't installed; from bridge/: uv sync --group socialize") from None
        if not model_path.exists():
            raise RuntimeError(f"no {model_path.name}; from bridge/: sh features/socialize/get_models.sh")
        self._open_image = PIL.Image.open
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2  # leave the other cores to the voice
        self.session = onnxruntime.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        model_input = self.session.get_inputs()[0]
        self._input_name = model_input.name
        self._size = model_input.shape[2]
        self._strides = np.concatenate([np.full((self._size // s) ** 2, s) for s in STRIDES])

    def tallest_person(self, jpeg: bytes) -> float:
        """The tallest person's share of the picture's height (0..1), 0.0 with nobody in it."""
        image = self._open_image(io.BytesIO(jpeg)).convert("RGB")
        scale = self._size / max(image.size)
        width, height = (round(side * scale) for side in image.size)
        canvas = np.full((self._size, self._size, 3), PADDING_GREY, np.float32)
        canvas[:height, :width] = np.asarray(image.resize((width, height)))[:, :, ::-1]  # the model wants BGR
        boxes = self.session.run(None, {self._input_name: canvas.transpose(2, 0, 1)[None]})[0][0]
        # Each row: x, y, log width, log height (in strides), objectness, then one score per class.
        is_person = boxes[:, 4] * boxes[:, 5 + PERSON_CLASS] >= MIN_SCORE
        heights = np.exp(boxes[is_person, 3]) * self._strides[is_person] / height
        return min(1.0, float(heights.max(initial=0.0)))


def jpeg_frames(url: str) -> Iterator[bytes]:
    """The relay's pictures, newest as they come. Ends with an OSError when the stream does."""
    with urllib.request.urlopen(url, timeout=STREAM_TIMEOUT_S) as stream:
        while line := stream.readline():
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
                stream.readline()
                yield stream.read(length)
    raise ConnectionError("the stream ended")


class CameraEyes:
    def __init__(self, options: dict, robot):
        self.url = options.get("url", DEFAULT_URL)
        self.every_s = options.get("every_s", 0.25)
        self.presence = Presence(options["near_height"], options.get("gone_s", 4.0))
        self.detector = PersonDetector()

    def start(self, emit) -> None:
        threading.Thread(target=self._watch, args=(emit,), daemon=True, name="eyes").start()

    def _watch(self, emit) -> None:
        working = None
        while True:
            try:
                for height in self._heights():
                    now = time.monotonic()
                    if not working:
                        print(f"  (eyes: watching {self.url})")
                        working = True
                        self.presence.camera_back(now)
                    event = self.presence.update(height, now)
                    if event is not None:
                        print(f"  (eyes: person height {height:.2f})")
                        emit(event)
            except (OSError, http.client.HTTPException) as e:
                if working is not False:
                    print(f"  (eyes: no camera at {self.url}: {e}; is the camera relay running? retrying)")
                working = False
            time.sleep(RETRY_S)

    def _heights(self) -> Iterator[float]:
        next_at = 0.0
        # Every picture is read, so none pile up; only some are looked at.
        for jpeg in jpeg_frames(self.url):
            if time.monotonic() >= next_at:
                next_at = time.monotonic() + self.every_s
                yield self.detector.tallest_person(jpeg)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=DEFAULT_URL, help="the relay's camera (default: %(default)s)")
    args = parser.parse_args()
    eyes = CameraEyes({"url": args.url, "every_s": 0.5, "near_height": 1.0}, None)
    print("The tallest person's share of the picture. Stand where the robot should greet you. Ctrl-C to stop.")
    try:
        for height in eyes._heights():
            print(f"{height:.2f}  {'#' * round(height * 40)}" if height else "nobody", flush=True)
    except KeyboardInterrupt:
        pass
    except (OSError, http.client.HTTPException) as e:
        raise SystemExit(f"no camera at {args.url}: {e}; is the camera relay running?") from None


if __name__ == "__main__":
    main()
