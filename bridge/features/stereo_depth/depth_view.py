"""Depth from the head stereo camera, live from the camera relay or from two saved pictures.

The window shows the two straightened eyes on top (rows should match) and the depth below
(red = near, blue = far, black = no match). Click anywhere in the bottom-left depth picture,
or the top-left eye, to read the distance there. Reads only: never commands the robot.

    uv run --with opencv-python python features/stereo_depth/depth_view.py                 # live, Thor's relay
    uv run --with opencv-python python features/stereo_depth/depth_view.py --relay http://127.0.0.1:8090
    uv run --with opencv-python python features/stereo_depth/depth_view.py --images ../temp/cam0.jpg ../temp/cam1.jpg
    uv run --with opencv-python --with onnxruntime python features/stereo_depth/depth_view.py --people   # + people's distances

Keys: q quit, space pause/resume, l row lines on/off, s save the pair and depth.
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from calibration import HEAD_CAMERA, Rectifier, make_rectifier
from depth import colour_depth, compute_depth, depth_at, make_matcher
from people import PersonDetector, measure_people
from relay_frames import RelayPair

THOR_RELAY = "http://172.16.68.113:8090"
WINDOW = "head stereo depth"
SAVE_DIR = Path(__file__).resolve().parents[2] / "outputs" / "stereo_depth"
ROW_LINE_EVERY_PX = 31
TEXT = (255, 255, 255)
MARK = (0, 255, 255)
PERSON = (255, 0, 255)


class View:
    """What's on screen, plus the clicked point and its distance."""

    def __init__(self, rectifier: Rectifier, detector: PersonDetector | None):
        self.rectifier = rectifier
        self.detector = detector
        self.people = []
        self.click: tuple[int, int] | None = None
        self.show_rows = True
        self.paused = False
        self.left = self.right = None
        self.depth_m = None
        self.note = ""

    def on_mouse(self, event, x, y, _flags, _param) -> None:
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        width, height = self.rectifier.size
        self.click = (x % width, y % height) if x < width else None

    def draw(self) -> np.ndarray:
        width, height = self.rectifier.size
        left, right = self.left.copy(), self.right.copy()
        if self.show_rows:
            for y in range(ROW_LINE_EVERY_PX, height, ROW_LINE_EVERY_PX):
                cv2.line(left, (0, y), (width, y), (0, 255, 0), 1)
                cv2.line(right, (0, y), (width, y), (0, 255, 0), 1)
        depth_picture = colour_depth(self.depth_m)
        for person in self.people:
            label = f"{person.distance_m:.2f} m" if person.distance_m is not None else "? m"
            label += f", {person.bearing_deg:+.0f} deg"
            x, y, w, h = person.box
            for picture in (left, depth_picture):
                cv2.rectangle(picture, (x, y), (x + w, y + h), PERSON, 2)
                cv2.putText(picture, label, (x, max(18, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, PERSON, 2)
        info = np.zeros_like(depth_picture)
        lines = [self.note, f"view {width}x{height}, focal {self.rectifier.focal_px:.0f} px, "
                 f"eyes {self.rectifier.baseline_m * 1000:.1f} mm apart",
                 "click the left eye or the depth picture", "q quit  space pause  l lines  s save"]
        if self.click:
            x, y = self.click
            distance = depth_at(self.depth_m, x, y)
            label = f"{distance:.2f} m" if distance is not None else "no match here"
            lines.insert(0, f"at ({x}, {y}): {label}")
            for picture in (left, depth_picture):
                cv2.drawMarker(picture, (x, y), MARK, cv2.MARKER_CROSS, 20, 2)
                cv2.putText(picture, label, (x + 12, y - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.7, MARK, 2)
        if self.detector:
            lines.append(f"people: {len(self.people)} (distance to the torso, + deg = robot's left)")
        for row, text in enumerate(lines):
            cv2.putText(info, text, (12, 30 + 28 * row), cv2.FONT_HERSHEY_SIMPLEX, 0.6, TEXT, 1)
        return np.vstack([np.hstack([left, right]), np.hstack([depth_picture, info])])

    def save(self) -> Path:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        stem = SAVE_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
        cv2.imwrite(f"{stem}_left.png", self.left)
        cv2.imwrite(f"{stem}_right.png", self.right)
        np.save(f"{stem}_depth_m.npy", self.depth_m)
        return stem


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--relay", default=THOR_RELAY, help=f"camera relay address (default {THOR_RELAY})")
    parser.add_argument("--images", nargs=2, metavar=("LEFT", "RIGHT"), help="two saved pictures instead of the relay")
    parser.add_argument("--fov", type=float, default=90.0, help="degrees of view kept when straightening (default 90)")
    parser.add_argument("--people", action="store_true", help="find people and show how far each one is")
    parser.add_argument("--width", type=int, default=640, help="width of the straightened pictures (default 640)")
    return parser.parse_args()


def rectifier_for(image: np.ndarray, args: argparse.Namespace) -> Rectifier:
    height, width = image.shape[:2]
    rig = HEAD_CAMERA.scaled_to((width, height))
    out_size = (args.width, round(args.width * height / width))
    return make_rectifier(rig, out_size, args.fov)


def make_detector(args: argparse.Namespace) -> PersonDetector | None:
    if not args.people:
        return None
    try:
        return PersonDetector()
    except RuntimeError as problem:
        sys.exit(str(problem))


def show(view: View, matcher, left_image: np.ndarray, right_image: np.ndarray, note: str) -> None:
    view.left, view.right = view.rectifier.straighten(left_image, right_image)
    started = time.monotonic()
    result = compute_depth(matcher, view.left, view.right, view.rectifier.focal_px, view.rectifier.baseline_m)
    view.depth_m = result.depth_m
    took = f"depth in {1000 * (time.monotonic() - started):.0f} ms"
    if view.detector:
        started = time.monotonic()
        found = view.detector.find(view.left)
        view.people = measure_people(found, view.depth_m, view.rectifier.focal_px, view.rectifier.size[0] / 2)
        took += f", people in {1000 * (time.monotonic() - started):.0f} ms"
    view.note = f"{note}, {took}"


def handle_key(view: View) -> bool:
    """Reacts to a key press; False when it's time to quit."""
    key = cv2.waitKey(30) & 0xFF
    if key == ord("q"):
        return False
    if key == ord(" "):
        view.paused = not view.paused
    elif key == ord("l"):
        view.show_rows = not view.show_rows
    elif key == ord("s") and view.depth_m is not None:
        print(f"saved {view.save()}_*")
    return True


def run_images(args: argparse.Namespace) -> None:
    left_image, right_image = (cv2.imread(path) for path in args.images)
    if left_image is None or right_image is None:
        sys.exit(f"can't read {args.images}")
    view = View(rectifier_for(left_image, args), make_detector(args))
    show(view, make_matcher(), left_image, right_image, "saved pictures")
    cv2.namedWindow(WINDOW)
    cv2.setMouseCallback(WINDOW, view.on_mouse)
    while True:
        cv2.imshow(WINDOW, view.draw())
        if not handle_key(view):
            break


def run_relay(args: argparse.Namespace) -> None:
    pair = RelayPair(args.relay)
    print(f"reading {args.relay}/head/0 and /head/1 (ctrl-c or q to stop)")
    matcher, view, last_arrivals = make_matcher(), None, None
    detector = make_detector(args)
    try:
        while True:
            if pair.error():
                sys.exit(pair.error())
            newest = pair.newest()
            if newest is None:
                time.sleep(0.1)
                continue
            left, right = newest
            if view is None:
                view = View(rectifier_for(left.image, args), detector)
                cv2.namedWindow(WINDOW)
                cv2.setMouseCallback(WINDOW, view.on_mouse)
            arrivals = (left.arrived_s, right.arrived_s)
            if not view.paused and arrivals != last_arrivals:
                gap_ms = 1000 * abs(left.arrived_s - right.arrived_s)
                show(view, matcher, left.image, right.image, f"live, eyes arrived {gap_ms:.0f} ms apart")
                last_arrivals = arrivals
            cv2.imshow(WINDOW, view.draw())
            if not handle_key(view):
                break
    except KeyboardInterrupt:
        pass
    finally:
        pair.close()


def main() -> None:
    args = parse_args()
    if args.images:
        run_images(args)
    else:
        run_relay(args)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
