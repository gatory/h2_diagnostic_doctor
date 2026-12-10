"""Head tracking, part 1 (runs INSIDE the PyTorch container): find a person in the head stream, send where they are.

Reads only. Commands nothing; it doesn't even know about the robot.

    # host: the camera relay must be running (bridge/camera_relay/, port 8090); it shares the left eye
    # with the dashboard's camera window and the camera check, so all can use it at the same time
    # container (python, ultralytics and opencv-python-headless installed, see README.md):
    python detect_person.py                       # the relay's left eye in, UDP 127.0.0.1:5600 out
    python detect_person.py --url tcp://127.0.0.1:5000   # the old way: a gst-launch stream of its own
    python detect_person.py --save-every 30       # also write latest.jpg (boxes drawn) every 30 frames

One small JSON message per processed frame goes over UDP to head_shadow.py on the host:

    {"t": 1764... , "person": true, "ex": 0.31, "ey": -0.12, "area": 0.08, "count": 2}

ex, ey: where the tracked person is relative to the image centre, -1..1 (ex > 0: right of centre,
ey > 0: below centre). The aim point is the upper part of the box (about the face), not its middle.
area: the box's share of the image. count: people seen. {"person": false} when nobody is seen.
"""

import argparse
import json
import socket
import threading
import time

import cv2
from ultralytics import YOLO

PERSON = 0  # COCO class id
AIM_FROM_TOP = 0.2  # aim this far down the box (0 = top edge): about the face
STICK_RADIUS = 0.25  # keep following the same person if their centre moved less than this (image fraction)


class LatestFrame:
    """Reads the stream in its own thread and keeps only the newest frame, so delay never builds up."""

    def __init__(self, url):
        self.cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if not self.cap.isOpened():
            raise SystemExit(f"Can't open {url}: is the camera relay running on the host (bridge/camera_relay/)?")
        self.lock = threading.Lock()
        self.frame = None
        self.seq = 0  # counts frames read, so the main loop knows when one is new
        self.running = True
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while self.running:
            ok, frame = self.cap.read()
            if not ok:
                self.running = False
                break
            with self.lock:
                self.frame, self.seq = frame, self.seq + 1

    def newest(self):
        with self.lock:
            return self.frame, self.seq


def pick(boxes, previous):
    """The person to follow: the one nearest the previous pick if close enough, else the biggest box.

    boxes: [(cx, cy, w, h)] as image fractions (0..1); previous: (cx, cy) or None.
    """
    if not boxes:
        return None
    if previous is not None:
        nearest = min(boxes, key=lambda b: (b[0] - previous[0]) ** 2 + (b[1] - previous[1]) ** 2)
        if ((nearest[0] - previous[0]) ** 2 + (nearest[1] - previous[1]) ** 2) ** 0.5 < STICK_RADIUS:
            return nearest
    return max(boxes, key=lambda b: b[2] * b[3])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8090/head/0",
                        help="the head camera: the relay's left eye (default: %(default)s)")
    parser.add_argument("--udp", default="127.0.0.1:5600", help="where to send detections (default: %(default)s)")
    parser.add_argument("--model", default="yolo11n.pt", help="YOLO model (default: %(default)s)")
    parser.add_argument("--conf", type=float, default=0.5, help="minimum confidence (default: %(default)s)")
    parser.add_argument("--save-every", type=int, default=0, metavar="N",
                        help="write latest.jpg with the boxes drawn every N frames (default: off)")
    args = parser.parse_args()

    host, port = args.udp.rsplit(":", 1)
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    model = YOLO(args.model)
    stream = LatestFrame(args.url)
    print(f"Reading {args.url}, sending to udp://{args.udp}. Ctrl-C to stop.")

    previous = None  # (cx, cy) of the person followed last
    last_seq, done, report_at = 0, 0, time.monotonic() + 1.0
    message = {}
    try:
        while stream.running:
            frame, seq = stream.newest()
            if frame is None or seq == last_seq:
                time.sleep(0.002)
                continue
            last_seq = seq
            result = model.predict(frame, classes=[PERSON], conf=args.conf, device=0, verbose=False)[0]
            boxes = [tuple(b) for b in result.boxes.xywhn.tolist()]
            chosen = pick(boxes, previous)
            if chosen is None:
                previous = None
                message = {"t": time.time(), "person": False, "count": 0}
            else:
                cx, cy, w, h = chosen
                previous = (cx, cy)
                aim_y = (cy - h / 2) + AIM_FROM_TOP * h
                message = {"t": time.time(), "person": True, "ex": round(2 * cx - 1, 4),
                           "ey": round(2 * aim_y - 1, 4), "area": round(w * h, 4), "count": len(boxes)}
            out.sendto(json.dumps(message).encode(), (host, int(port)))
            done += 1
            if args.save_every and done % args.save_every == 0:
                cv2.imwrite("latest.jpg", result.plot())
            if time.monotonic() >= report_at:
                where = (f"ex {message['ex']:+.2f} ey {message['ey']:+.2f}" if message["person"] else "nobody")
                print(f"{done:4d} frames/s  people {message['count']}  {where}")
                done, report_at = 0, report_at + 1.0
    except KeyboardInterrupt:
        pass
    finally:
        stream.running = False
    print("Stream ended." if not stream.running else "Stopped.")


if __name__ == "__main__":
    main()
