"""CameraPoller: asks the camera relay how the cameras are, in its own thread.

CameraRound is what one round asks; CameraPoller runs it in a PeriodicPoller (periodic.py).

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

Each round hands out one message on CAMERA_TOPIC (telemetry/constants.py), answered or not:

    {"reachable": True,  "error": None, "cameras": {"head/0": {"ok": True, "fps": 30.0, ...}, ...}}
    {"reachable": False, "error": "connection refused", "cameras": {}}

Only the live source runs one. What the numbers mean for the robot's health is
checkup's call (checkup/rules/cameras.py).
"""

import json
import time
import urllib.error
import urllib.request

from h2_bridge.telemetry.constants import CAMERA_POLL_S, CAMERA_TOPIC, CHECK_TIMEOUT_S, HEALTH_TIMEOUT_S
from h2_bridge.telemetry.sources.pollers.periodic import PeriodicPoller


def http_json(method, url, timeout):
    """One request, the answer's JSON. Raises OSError (unreachable, timeout, HTTP error) or ValueError."""
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.load(answer)


class CameraRound:
    """One camera round: POST /check until one is answered, then GET /health.

    Parameters
    ----------
    relay : str
        The relay's address, e.g. "http://127.0.0.1:8090".
    fetch : callable
        fetch(method, url, timeout) -> dict; http_json, or a fake in tests.
    always_check : bool
        POST /check every round, for fresh numbers each time (`telemetry cameras`). Opens the cameras.
    """

    topic = CAMERA_TOPIC

    def __init__(self, relay, fetch=http_json, always_check=False):
        self.relay = relay.rstrip("/")
        self._fetch = fetch
        self._always_check = always_check
        self.checked = False  # a /check has been answered

    def ask(self):
        method, path, timeout = ("GET", "/health", HEALTH_TIMEOUT_S) if self.checked and not self._always_check else \
            ("POST", "/check", CHECK_TIMEOUT_S)
        try:
            answer = self._fetch(method, self.relay + path, timeout)
            cameras = answer["cameras"]
            if not isinstance(cameras, dict):
                raise ValueError("'cameras' isn't an object")
        except (OSError, ValueError, KeyError, TypeError) as e:
            return {"reachable": False, "error": _why(e), "cameras": {}}
        self.checked = True
        return {"reachable": True, "error": None, "cameras": cameras}


def CameraPoller(relay, put, every_s=CAMERA_POLL_S, clock=time.time, fetch=http_json):  # noqa: N802 (named like the class it returns)
    """A PeriodicPoller running a CameraRound: put(t, CAMERA_TOPIC, data) once per `every_s`.

    A function, not a class: the thread is PeriodicPoller's, the questions are CameraRound's.
    A /check in progress can outlast stop()'s wait; the thread is a daemon, so that's harmless.
    """
    return PeriodicPoller(CameraRound(relay, fetch), put, every_s, clock, name="camera-poller")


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
