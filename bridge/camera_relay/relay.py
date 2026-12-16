"""Camera relay: the H2's cameras as MJPEG over HTTP, for the dashboard and other programs.

Runs on the Thor, standalone: never imported by h2_bridge, never sends
anything to the robot. A browser shows a stream with a plain
<img src="http://<thor>:8090/head/0">; OpenCV reads the same address.

    GET  /head/0, /head/1     head stereo eyes, left / right (Argus sensors 0 and 1, on the Thor)
    GET  /wrist/0, /wrist/1   wrist cameras, left / right (/dev/video0 and /dev/video2 on PC2, via SSH)
    GET  /                    test page with all four
    GET  /cameras             JSON: the cameras and how many are watching each
    POST /check               health check: opens each camera ~3 s, answers with the numbers
    GET  /health              the last check's numbers, plus live numbers for cameras being watched;
                              never opens a camera

Shared and on demand: each camera has one capture, started by its first viewer
and stopped a few seconds after its last one leaves; every viewer gets the
newest pictures from it (a slow viewer skips pictures instead of falling
behind). The capture programs (gst-launch-1.0, ffmpeg) write multipart JPEG;
the relay splits it into pictures, which is also how it counts them for the
health check. The relay only measures: what counts as healthy is decided by
the bridge's checkup rule.

    uv run python camera_relay/relay.py            # on the Thor
    uv run python camera_relay/relay.py --fake     # anywhere: test patterns, needs ffmpeg
    uv run python camera_relay/relay.py --fake --fake-fault head/1=freeze --fake-fault wrist/1=fail
"""

import argparse
import hashlib
import json
import selectors
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOUNDARY = b"frame"
CHUNK = 64 * 1024
FIRST_FRAME_S = 8.0  # a capture that sends no picture this long after starting has failed
STALL_S = 5.0        # a running capture that sends no picture this long is stuck: stop it
LINGER_S = 3.0       # keep a capture this long after its last viewer leaves (quick off/on is free)
STOP_WAIT_S = 3.0    # after SIGINT, wait this long before killing
SEND_TIMEOUT_S = 10.0  # a viewer that takes no data this long is dropped (vanished browser)
SETTLE_S = 1.0       # a health check waits this long after the first picture: extra ones arrive in a burst at the start
CHECK_S = 2.0        # ... then counts pictures this long
FPS_WINDOW_S = 2.0   # live frame rate: over this window
FROZEN_N = 5         # this many identical pictures in a row = frozen (a live sensor always has noise)

HEAD_SIZE = (640, 496)    # a quarter of 2560 x 1984, same shape
HEAD_FPS = 30             # Argus has one mode, 30 fps
WRIST_SIZE = (640, 480)
WRIST_FPS = 15
WRIST_DEVICES = {"0": "/dev/video0", "1": "/dev/video2"}
LABELS = {"head/0": "left eye", "head/1": "right eye", "wrist/0": "left wrist", "wrist/1": "right wrist"}


# ---------------------------------------------------------------- capture commands


def head_command(sensor: str) -> list[str]:
    # Argus has one mode (2560x1984 @ 30); scale on the GPU, JPEG in hardware.
    w, h = HEAD_SIZE
    return [
        "gst-launch-1.0", "-q", "-e",
        "nvarguscamerasrc", f"sensor-id={sensor}",
        "!", "video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1",
        "!", "nvvidconv", "!", f"video/x-raw(memory:NVMM),width={w},height={h}",
        "!", "nvjpegenc",
        "!", "multipartmux", f"boundary={BOUNDARY.decode()}",
        "!", "fdsink", "fd=1",
    ]


def wrist_command(index: str, pc2: str) -> list[str]:
    # The camera sends MJPEG itself: ffmpeg only copies the JPEGs (no decoding).
    w, h = WRIST_SIZE
    remote = (
        "ffmpeg -hide_banner -loglevel error -f v4l2 -input_format mjpeg"
        f" -video_size {w}x{h} -framerate {WRIST_FPS} -i {WRIST_DEVICES[index]}"
        f" -c:v copy -f mpjpeg -boundary_tag {BOUNDARY.decode()} -"
    )
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", pc2, remote]


def fake_command(name: str, fault: str | None) -> list[str]:
    """A test pattern with the camera's name on it, for work off the robot.
    Faults: freeze (the same picture over and over), slow (5 fps), fail (exits at once)."""
    if fault == "fail":
        return ["sh", "-c", "echo 'fake capture failure' >&2; exit 1"]
    w, h = HEAD_SIZE if name.startswith("head") else WRIST_SIZE
    fps = 5 if fault == "slow" else (HEAD_FPS if name.startswith("head") else WRIST_FPS)
    source = f"color=c=gray:size={w}x{h}:rate={fps}" if fault == "freeze" else f"testsrc2=size={w}x{h}:rate={fps}"
    label = name.replace("/", " ")
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-f", "lavfi", "-i", source,
        "-vf", f"drawtext=text='{label}':fontsize=32:fontcolor=white:x=w-tw-16:y=h-th-16",
        "-c:v", "mjpeg", "-q:v", "5", "-f", "mpjpeg", "-boundary_tag", BOUNDARY.decode(), "-",
    ]


# ---------------------------------------------------------------- reading the captures


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from a JPEG's frame header, without decoding it; None if not found."""
    i = 2  # after the start-of-image marker
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):  # a start-of-frame marker
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")  # skip this segment
    return None


class MultipartReader:
    """Splits a capture's multipart output into JPEGs. Uses Content-Length when the part has one
    (ffmpeg, multipartmux), otherwise the next boundary."""

    def __init__(self, stream):
        self._stream = stream
        self._sel = selectors.DefaultSelector()
        self._sel.register(stream, selectors.EVENT_READ)
        self._buf = bytearray()

    def next(self, timeout: float) -> bytes | None:
        """The next JPEG, or None if the stream ended or sent nothing for `timeout` seconds."""
        while True:
            jpeg = self._take()
            if jpeg is not None:
                return jpeg
            if not self._sel.select(timeout):
                return None
            chunk = self._stream.read1(CHUNK)
            if not chunk:
                return None
            self._buf += chunk

    def _take(self) -> bytes | None:
        start = self._buf.find(b"--" + BOUNDARY)
        if start < 0:
            return None
        head_end = self._buf.find(b"\r\n\r\n", start)
        if head_end < 0:
            return None
        body = head_end + 4
        length = None
        for line in bytes(self._buf[start:head_end]).split(b"\r\n")[1:]:
            key, _, value = line.partition(b":")
            if key.strip().lower() == b"content-length":
                length = int(value.strip())
        if length is not None:
            if len(self._buf) < body + length:
                return None
            jpeg = bytes(self._buf[body:body + length])
            del self._buf[:body + length]
            return jpeg
        nxt = self._buf.find(b"--" + BOUNDARY, body)
        if nxt < 0:
            return None
        jpeg = bytes(self._buf[body:nxt]).rstrip(b"\r\n")
        del self._buf[:nxt]
        return jpeg


def stop(proc: subprocess.Popen) -> None:
    # SIGINT first: gst-launch -e then ends cleanly, which Argus likes better than a kill.
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(STOP_WAIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- one camera, shared


class Frame:
    __slots__ = ("jpeg", "t", "n")

    def __init__(self, jpeg: bytes, t: float, n: int):
        self.jpeg, self.t, self.n = jpeg, t, n


class Camera:
    """One camera's capture, shared by every viewer. join() starts it if needed, leave() stops it
    LINGER_S after the last viewer leaves. A reader thread splits its output into pictures and
    keeps the newest one plus the numbers the health check reports."""

    def __init__(self, name: str, command):
        self.name = name
        self._command = command  # () -> argv
        self._cond = threading.Condition()
        self._proc: subprocess.Popen | None = None
        self._run = 0            # one per capture started; a viewer stops when its run ends
        self._viewers = 0        # streams to browsers and programs
        self._checkers = 0       # health checks sampling it
        self._stop_timer: threading.Timer | None = None
        self._stopping: subprocess.Popen | None = None  # a capture still shutting down
        self._reset_stats()
        self.error: str | None = None  # why the last capture ended, if it failed

    def _reset_stats(self):
        self.frame: Frame | None = None
        self._times = deque(maxlen=256)   # arrival times, for the live frame rate
        self._sizes = deque(maxlen=64)    # JPEG sizes, bytes
        self._hashes = deque(maxlen=FROZEN_N)
        self.size: tuple[int, int] | None = None

    # -- viewers

    def join(self, checker: bool = False) -> int:
        """Count one more user and make sure the capture runs. Returns the run it joined."""
        with self._cond:
            if checker:
                self._checkers += 1
            else:
                self._viewers += 1
            if self._stop_timer:
                self._stop_timer.cancel()
                self._stop_timer = None
            if self._proc is None:
                self._start()
            return self._run

    def leave(self, checker: bool = False) -> None:
        with self._cond:
            if checker:
                self._checkers -= 1
            else:
                self._viewers -= 1
            if self._viewers + self._checkers == 0 and self._proc is not None:
                self._stop_timer = threading.Timer(LINGER_S, self._stop_if_unused)
                self._stop_timer.daemon = True
                self._stop_timer.start()

    def next_frame(self, run: int, after: int, timeout: float) -> Frame | None:
        """The newest picture newer than number `after`, waiting up to `timeout`;
        None if run `run` ended (or nothing came)."""
        def ready():
            ended = self._run != run or self._proc is None
            return ended or (self.frame is not None and self.frame.n > after)
        with self._cond:
            self._cond.wait_for(ready, timeout)
            if self._run != run or self._proc is None:
                return None
            if self.frame is not None and self.frame.n > after:
                return self.frame
            return None

    @property
    def watched(self) -> int:
        return self._viewers

    # -- the capture

    def _start(self):  # holding _cond
        # The device must be free first: wait for a capture that is still shutting down.
        self._cond.wait_for(lambda: self._stopping is None, STOP_WAIT_S + 1)
        self._run += 1
        self._reset_stats()
        self.error = None
        try:
            proc = subprocess.Popen(self._command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    stdin=subprocess.DEVNULL)
        except OSError as err:  # e.g. gst-launch-1.0 or ssh not installed
            self.error = f"can't start the capture: {err}"
            log(f"{self.name}: {self.error}")
            self._cond.notify_all()
            return
        self._proc = proc
        log(f"{self.name}: capture started")
        threading.Thread(target=self._pump, args=(proc, self._run), name=f"capture-{self.name}",
                         daemon=True).start()

    def _pump(self, proc: subprocess.Popen, run: int):
        reader = MultipartReader(proc.stdout)
        timeout = FIRST_FRAME_S
        n = 0
        reason = "capture ended"
        while True:
            jpeg = reader.next(timeout)
            if jpeg is None:
                reason = "no picture" if n == 0 else ("capture stalled" if proc.poll() is None else "capture ended")
                break
            n += 1
            now = time.time()
            with self._cond:
                if self._run != run:
                    reason = "stopped"
                    break
                if n == 1:
                    self.size = jpeg_size(jpeg)
                self.frame = Frame(jpeg, now, n)
                self._times.append(now)
                self._sizes.append(len(jpeg))
                self._hashes.append(hashlib.blake2b(jpeg, digest_size=8).digest())
                self._cond.notify_all()
            timeout = STALL_S
        stop(proc)
        err = proc.stderr.read().decode(errors="replace").strip().splitlines()
        with self._cond:
            if self._run == run and self._proc is proc:
                self._proc = None
                if reason != "stopped":
                    self.error = f"{reason}: {err[-1]}" if err else reason
                self._cond.notify_all()
        log(f"{self.name}: capture stopped ({self.error or reason}), {n} pictures")

    def _stop_if_unused(self):
        with self._cond:
            if self._viewers + self._checkers > 0 or self._proc is None:
                return
            proc, self._proc = self._proc, None
            self._run += 1  # the reader sees its run is over and doesn't record an error
            self._stopping = proc
            self._cond.notify_all()
        stop(proc)
        with self._cond:
            self._stopping = None
            self._cond.notify_all()
        log(f"{self.name}: nobody watching, capture stopped")

    def stop_now(self):
        with self._cond:
            proc, self._proc = self._proc, None
            self._run += 1
            if self._stop_timer:
                self._stop_timer.cancel()
            self._cond.notify_all()
        if proc:
            stop(proc)

    # -- numbers for the health check

    def numbers(self, since: float | None = None) -> dict:
        """What the capture looks like now; the frame rate counts pictures after `since`
        (default: the last FPS_WINDOW_S)."""
        with self._cond:
            now = time.time()
            start = since if since is not None else now - FPS_WINDOW_S
            recent = [t for t in self._times if t > start]
            span = now - start
            sizes = list(self._sizes)
            return {
                "ok": self.frame is not None and self._proc is not None,
                "fps": round(len(recent) / span, 1) if span > 0 else None,
                "width": self.size[0] if self.size else None,
                "height": self.size[1] if self.size else None,
                "frozen": len(self._hashes) == FROZEN_N and len(set(self._hashes)) == 1,
                "jpeg_kb": round(sum(sizes) / len(sizes) / 1024, 1) if sizes else None,
                "error": self.error,
            }


# ---------------------------------------------------------------- all cameras


class Cameras:
    def __init__(self, fake: bool, pc2: str, faults: dict[str, str]):
        self.fake = fake
        self.names = list(LABELS)
        self.cams = {n: Camera(n, self._command_for(n, fake, pc2, faults.get(n))) for n in self.names}
        self.requested_fps = {n: HEAD_FPS if n.startswith("head") else WRIST_FPS for n in self.names}
        self._last_check: dict[str, dict] = {}
        self._check_lock = threading.Lock()  # one health check at a time
        self._lock = threading.Lock()

    @staticmethod
    def _command_for(name, fake, pc2, fault):
        if fake:
            return lambda: fake_command(name, fault)
        kind, index = name.split("/")
        return (lambda: head_command(index)) if kind == "head" else (lambda: wrist_command(index, pc2))

    def check(self) -> dict:
        """Open every camera (sharing it if someone is watching), let it settle for SETTLE_S, count
        pictures for CHECK_S, and keep the result for /health. The cameras are checked at the same time."""
        with self._check_lock:
            results = {}

            def one(name):
                cam = self.cams[name]
                watched = cam.watched > 0
                run = cam.join(checker=True)
                try:
                    first = cam.next_frame(run, 0, FIRST_FRAME_S)
                    if first is None:
                        numbers = cam.numbers()
                        numbers["ok"] = False
                        numbers["error"] = cam.error or "no picture"
                    else:
                        time.sleep(SETTLE_S)
                        since = time.time()
                        time.sleep(CHECK_S)
                        numbers = cam.numbers(since)
                finally:
                    cam.leave(checker=True)
                results[name] = self._entry(name, numbers, watched=watched, how="check")

            threads = [threading.Thread(target=one, args=(n,)) for n in self.names]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            with self._lock:
                self._last_check = {n: results[n] for n in self.names}
            log("check: " + ", ".join(f"{n} {'ok' if r['ok'] else 'FAILED'} {r['fps']} fps"
                                      for n, r in self._last_check.items()))
            return self.health()

    def health(self) -> dict:
        """Per camera: live numbers if someone is watching it, else the last check's (None if never)."""
        with self._lock:
            last = dict(self._last_check)
        cameras = {}
        for name, cam in self.cams.items():
            if cam.watched and cam.frame is not None:
                cameras[name] = self._entry(name, cam.numbers(), watched=True, how="live")
            else:
                cameras[name] = last.get(name)
        return {"fake": self.fake, "check_s": CHECK_S, "cameras": cameras}

    def _entry(self, name, numbers, watched, how):
        return {"name": name, "label": LABELS[name], "requested_fps": self.requested_fps[name],
                **numbers, "watched": watched, "from": how, "checked_at": round(time.time(), 3)}

    def status(self) -> dict:
        return {"fake": self.fake, "cameras": [
            {"name": n, "label": LABELS[n], "path": f"/{n}", "viewers": self.cams[n].watched} for n in self.names]}

    def stop_all(self):
        for cam in self.cams.values():
            cam.stop_now()


# ---------------------------------------------------------------- HTTP


TEST_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Camera relay</title>
<style>body{background:#111;color:#ccc;font:14px sans-serif}div{display:inline-block;margin:6px}
img{display:block;width:480px;background:#222}</style></head><body>
%s</body></html>"""


class Handler(BaseHTTPRequestHandler):
    cameras: Cameras  # set on the class in main()

    def log_message(self, fmt, *args):  # quieter than the default: our own log only
        pass

    def do_GET(self):
        path = self.path.split("?")[0].strip("/")
        if path == "":
            tiles = "".join(f'<div>{LABELS[n]}<img src="/{n}"></div>' for n in self.cameras.names)
            return self._send(200, "text/html; charset=utf-8", TEST_PAGE % tiles)
        if path == "cameras":
            return self._json(self.cameras.status())
        if path == "health":
            return self._json(self.cameras.health())
        if path in self.cameras.cams:
            return self._stream(self.cameras.cams[path])
        return self._send(404, "text/plain", "not found\n")

    def do_POST(self):
        if self.path.split("?")[0].strip("/") == "check":
            return self._json(self.cameras.check())
        return self._send(404, "text/plain", "not found\n")

    def _json(self, data) -> None:
        self._send(200, "application/json", json.dumps(data))

    def _send(self, code: int, ctype: str, body: str) -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _stream(self, cam: Camera) -> None:
        client = f"{self.client_address[0]}:{self.client_address[1]}"
        self.connection.settimeout(SEND_TIMEOUT_S)  # a viewer that stops taking data gets dropped
        run = cam.join()
        sent = 0
        started = time.monotonic()
        reason = "capture stopped"
        try:
            frame = cam.next_frame(run, 0, FIRST_FRAME_S + 1)
            if frame is None:
                reason = "no picture"
                return self._send(503, "text/plain", f"{cam.error or 'no picture: capture failed'}\n")
            log(f"{cam.name}: viewer {client} joined ({cam.watched} watching)")
            self.send_response(200)
            self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY.decode()}")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            while frame is not None:
                self.wfile.write(b"--" + BOUNDARY + b"\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(frame.jpeg)).encode() + b"\r\n\r\n" + frame.jpeg + b"\r\n")
                sent += len(frame.jpeg)
                frame = cam.next_frame(run, frame.n, STALL_S + 1)
        except OSError:  # broken pipe, reset, or the send timeout
            reason = "viewer left"
        finally:
            cam.leave()
            secs = time.monotonic() - started
            log(f"{cam.name}: viewer {client} gone ({reason}), {sent / 1e6:.1f} MB in {secs:.0f} s")


def _on_sigterm(signum, frame):
    raise KeyboardInterrupt


def main() -> None:
    parser = argparse.ArgumentParser(description="The H2's cameras as MJPEG over HTTP.")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--pc2", default="unitree@192.168.123.162",
                        help="SSH target for the wrist cameras (needs a key, no password)")
    parser.add_argument("--fake", action="store_true",
                        help="serve test patterns instead of the cameras (needs ffmpeg)")
    parser.add_argument("--fake-fault", action="append", default=[], metavar="CAMERA=FAULT",
                        help="with --fake: make one camera freeze, slow or fail, e.g. head/1=freeze")
    parser.add_argument("--check", action="store_true", help="run one health check at start")
    args = parser.parse_args()

    faults = {}
    for item in args.fake_fault:
        name, _, fault = item.partition("=")
        if name not in LABELS or fault not in ("freeze", "slow", "fail"):
            parser.error(f"--fake-fault {item!r}: CAMERA is one of {', '.join(LABELS)}; FAULT freeze, slow or fail")
        faults[name] = fault

    # systemd stops services with SIGTERM: treat it like Ctrl-C so captures are stopped.
    signal.signal(signal.SIGTERM, _on_sigterm)
    cameras = Cameras(args.fake, args.pc2, faults)
    Handler.cameras = cameras
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    log(f"camera relay on http://{args.host}:{args.port}/ {'(fake cameras)' if args.fake else ''}")
    if args.check:
        threading.Thread(target=cameras.check, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cameras.stop_all()
        server.server_close()


if __name__ == "__main__":
    main()
