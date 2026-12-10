"""Camera relay: the H2's cameras as MJPEG over HTTP, for the dashboard.

Runs on the Thor, standalone: never imported by h2_bridge, never sends
anything to the robot. A browser shows a stream with a plain
<img src="http://<thor>:8090/head/0">.

    /head/0, /head/1    head stereo eyes (Argus sensors 0 and 1, on the Thor)
    /wrist/0, /wrist/1  wrist cameras (/dev/video0 and /dev/video2 on PC2, via SSH)
    /                   test page with all four
    /cameras            JSON: which cameras exist and which are being watched

On demand: a camera's capture starts when a viewer connects and stops when
the viewer leaves, so nothing holds a camera while nobody watches. One
viewer per camera, and the newest wins: a new viewer stops the old stream
and takes the camera over (a browser that vanished without closing its
connection would otherwise keep the camera busy). The capture programs
(gst-launch-1.0, ffmpeg) already write multipart JPEG with the boundary
"frame"; the relay only passes their bytes on.

    uv run python camera_relay/relay.py            # on the Thor
    uv run python camera_relay/relay.py --fake     # anywhere: test pattern, needs ffmpeg
"""

import argparse
import json
import selectors
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOUNDARY = "frame"
CHUNK = 64 * 1024
STALL_S = 5.0        # no bytes for this long: the capture is stuck, stop it
STOP_WAIT_S = 3.0    # after SIGINT, wait this long before killing

HEAD_SIZE = (640, 496)    # a quarter of 2560 x 1984, same shape
WRIST_SIZE = (640, 480)
WRIST_FPS = 15
WRIST_DEVICES = {"0": "/dev/video0", "1": "/dev/video2"}


def head_command(sensor: str) -> list[str]:
    # Argus has one mode (2560x1984 @ 30); scale on the GPU, JPEG in hardware.
    w, h = HEAD_SIZE
    return [
        "gst-launch-1.0", "-q", "-e",
        "nvarguscamerasrc", f"sensor-id={sensor}",
        "!", "video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1",
        "!", "nvvidconv", "!", f"video/x-raw(memory:NVMM),width={w},height={h}",
        "!", "nvjpegenc",
        "!", "multipartmux", f"boundary={BOUNDARY}",
        "!", "fdsink", "fd=1",
    ]


def wrist_command(index: str, pc2: str) -> list[str]:
    # The camera sends MJPEG itself: ffmpeg only copies the JPEGs (no decoding).
    w, h = WRIST_SIZE
    remote = (
        "ffmpeg -hide_banner -loglevel error -f v4l2 -input_format mjpeg"
        f" -video_size {w}x{h} -framerate {WRIST_FPS} -i {WRIST_DEVICES[index]}"
        f" -c:v copy -f mpjpeg -boundary_tag {BOUNDARY} -"
    )
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", pc2, remote]


def fake_command(name: str) -> list[str]:
    # A moving test pattern with the camera's name on it, for work off the robot.
    w, h = HEAD_SIZE if name.startswith("head") else WRIST_SIZE
    label = name.replace("/", " ")
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
        "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=15",
        "-vf", f"drawtext=text='{label}':fontsize=32:fontcolor=white:x=w-tw-16:y=h-th-16",
        "-c:v", "mjpeg", "-q:v", "5", "-f", "mpjpeg", "-boundary_tag", BOUNDARY, "-",
    ]


class Cameras:
    """Which camera names exist, how to start each, and which are in use."""

    def __init__(self, fake: bool, pc2: str):
        self.fake = fake
        self.pc2 = pc2
        self.names = ["head/0", "head/1", "wrist/0", "wrist/1"]
        self._current: dict[str, subprocess.Popen] = {}  # camera -> its running capture
        self._lock = threading.Lock()  # guards _current
        # One per camera, held while a capture starts: the old capture must have let go of the
        # device before the new one opens it.
        self._starting = {n: threading.Lock() for n in self.names}

    def command(self, name: str) -> list[str]:
        if self.fake:
            return fake_command(name)
        kind, index = name.split("/")
        return head_command(index) if kind == "head" else wrist_command(index, self.pc2)

    def start(self, name: str) -> tuple[subprocess.Popen, bool]:
        """Start `name`'s capture, stopping the one already running (newest viewer wins).
        Returns the new process and whether an older viewer was replaced. Raises OSError if
        the capture program can't be started."""
        with self._starting[name]:
            with self._lock:
                old = self._current.get(name)
            if old is not None:
                stop(old)  # its handler sees the stream end and finishes by itself
            proc = subprocess.Popen(self.command(name), stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
            with self._lock:
                self._current[name] = proc
            return proc, old is not None

    def finish(self, name: str, proc: subprocess.Popen) -> None:
        stop(proc)
        with self._lock:
            if self._current.get(name) is proc:
                del self._current[name]

    def replaced(self, name: str, proc: subprocess.Popen) -> bool:
        with self._lock:
            return self._current.get(name) is not proc

    def stop_all(self) -> None:
        with self._lock:
            procs = list(self._current.values())
        for proc in procs:
            stop(proc)

    def status(self) -> dict:
        with self._lock:
            return {"fake": self.fake, "cameras": [
                {"name": n, "path": f"/{n}", "watched": n in self._current} for n in self.names]}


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
            tiles = "".join(f'<div>{n}<img src="/{n}"></div>' for n in self.cameras.names)
            return self._send(200, "text/html; charset=utf-8", TEST_PAGE % tiles)
        if path == "cameras":
            return self._send(200, "application/json", json.dumps(self.cameras.status()))
        if path not in self.cameras.names:
            return self._send(404, "text/plain", "no such camera\n")
        self._stream(path)

    def _send(self, code: int, ctype: str, body: str) -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _stream(self, name: str) -> None:
        client = f"{self.client_address[0]}:{self.client_address[1]}"
        try:
            proc, took_over = self.cameras.start(name)
        except OSError as err:  # e.g. gst-launch-1.0 or ssh not installed
            log(f"{name}: can't start the capture for {client}: {err}")
            return self._send(503, "text/plain", f"can't start the capture: {err}\n")
        if took_over:
            log(f"{name}: taken over by {client} (newest viewer wins)")
        sel = selectors.DefaultSelector()
        sel.register(proc.stdout, selectors.EVENT_READ)
        started = time.monotonic()
        sent = 0
        reason = "ended"
        try:
            first = self._read(sel, proc)
            if not first:
                stop(proc)
                err = proc.stderr.read().decode(errors="replace").strip()[-500:]
                log(f"{name}: capture failed to start for {client}: {err or 'no output'}")
                return self._send(503, "text/plain", f"capture failed: {err or 'no output'}\n")
            log(f"{name}: started for {client}")
            self.send_response(200)
            self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            chunk = first
            while chunk:
                self.wfile.write(chunk)
                sent += len(chunk)
                chunk = self._read(sel, proc)
            reason = ("replaced by a newer viewer" if self.cameras.replaced(name, proc)
                      else "capture stopped or stalled")
        except (BrokenPipeError, ConnectionResetError):
            reason = "viewer left"
        finally:
            sel.close()
            self.cameras.finish(name, proc)
            secs = time.monotonic() - started
            log(f"{name}: stopped for {client} ({reason}), {sent / 1e6:.1f} MB in {secs:.0f} s")

    @staticmethod
    def _read(sel: selectors.BaseSelector, proc: subprocess.Popen) -> bytes:
        # b"" when the capture ended or sent nothing for STALL_S.
        if not sel.select(STALL_S):
            return b""
        return proc.stdout.read1(CHUNK)


def _on_sigterm(signum, frame):
    raise KeyboardInterrupt


def main() -> None:
    parser = argparse.ArgumentParser(description="The H2's cameras as MJPEG over HTTP.")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--pc2", default="unitree@192.168.123.162",
                        help="SSH target for the wrist cameras (needs a key, no password)")
    parser.add_argument("--fake", action="store_true",
                        help="serve a test pattern instead of the cameras (needs ffmpeg)")
    args = parser.parse_args()

    # systemd stops services with SIGTERM: treat it like Ctrl-C so captures are stopped.
    signal.signal(signal.SIGTERM, _on_sigterm)
    Handler.cameras = Cameras(args.fake, args.pc2)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    log(f"camera relay on http://{args.host}:{args.port}/ {'(fake cameras)' if args.fake else ''}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        Handler.cameras.stop_all()
        server.server_close()


if __name__ == "__main__":
    main()
