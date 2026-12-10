"""CameraPoller: asks the camera relay how the cameras are, in its own thread.

    poller = CameraPoller("http://127.0.0.1:8090", put=source_inbox_put).start()
    ...                                   # put(t, CAMERA_TOPIC, data) about every 5 s
    poller.stop()

The relay (bridge/camera_relay/relay.py, a separate program) measures the cameras;
this only asks it, over plain HTTP, for small JSON. Video never comes into the bridge.

    1. POST /check until the relay answers one (the relay opens each camera ~2 s and
       counts its pictures). Asked again each round until then, since the relay may
       start after the bridge at boot.
    2. Then GET /health every `every_s`: the last check's numbers, or live numbers for a
       camera someone is watching. It never opens a camera.

Each round hands out one message on CAMERA_TOPIC (telemetry/core_topics.py), answered or not:

    {"reachable": True,  "error": None, "cameras": {"head/0": {"ok": True, "fps": 30.0, ...}, ...}}
    {"reachable": False, "error": "connection refused", "cameras": {}}

Only the live source runs one. What the numbers mean for the robot's health is
checkup's call (checkup/rules/cameras.py).
"""

import json
import threading
import time
import urllib.error
import urllib.request

from h2_bridge.telemetry.core_topics import CAMERA_TOPIC

CAMERA_POLL_S = 5.0     # one /health a second would be wasted: the numbers change slowly
CHECK_TIMEOUT_S = 20.0  # a check takes ~2 s after each camera's first picture, at most ~10 s
HEALTH_TIMEOUT_S = 2.0  # /health answers at once


def http_json(method, url, timeout):
    """One request, the answer's JSON. Raises OSError (unreachable, timeout, HTTP error) or ValueError."""
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.load(answer)


class CameraPoller:
    """A daemon thread that calls put(t, CAMERA_TOPIC, data) once per `every_s`.

    Parameters
    ----------
    relay : str
        The relay's address, e.g. "http://127.0.0.1:8090".
    put : callable
        put(t, topic, data): hands one message over. Called from this thread, so it must be thread-safe.
    every_s : float
        Time from one round to the next.
    clock : callable
        The message timestamps; time.time, like the live source's DDS messages.
    fetch : callable
        fetch(method, url, timeout) -> dict; http_json, or a fake in tests.
    """

    def __init__(self, relay, put, every_s=CAMERA_POLL_S, clock=time.time, fetch=http_json):
        self.relay = relay.rstrip("/")
        self._put = put
        self._every_s = every_s
        self._clock = clock
        self._fetch = fetch
        self.checked = False  # a /check has been answered
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="camera-poller", daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self, timeout_s=2.0):
        """Ask the thread to stop and wait for it (a check in progress may take longer: it's a daemon). Safe to call twice."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout_s)

    def _run(self):
        next_at = time.monotonic()
        while not self._stop.is_set():
            self.ask_once()
            next_at += self._every_s
            next_at = max(next_at, time.monotonic())  # never bank up missed rounds
            self._stop.wait(next_at - time.monotonic())

    def ask_once(self):
        """One round: a check until one is answered, then the health numbers; handed out as one message."""
        method, path, timeout = ("GET", "/health", HEALTH_TIMEOUT_S) if self.checked else \
            ("POST", "/check", CHECK_TIMEOUT_S)
        try:
            answer = self._fetch(method, self.relay + path, timeout)
            cameras = answer["cameras"]
            if not isinstance(cameras, dict):
                raise ValueError("'cameras' isn't an object")
        except (OSError, ValueError, KeyError, TypeError) as e:
            self._put(self._clock(), CAMERA_TOPIC, {"reachable": False, "error": _why(e), "cameras": {}})
            return
        self.checked = True
        self._put(self._clock(), CAMERA_TOPIC, {"reachable": True, "error": None, "cameras": cameras})


def _why(error):
    """A short reason for the dashboard: 'connection refused', 'timed out', 'HTTP 404', ..."""
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(error, TimeoutError):
        return "timed out"
    text = getattr(error, "strerror", None) or str(error)
    return text.lower() if text else type(error).__name__
