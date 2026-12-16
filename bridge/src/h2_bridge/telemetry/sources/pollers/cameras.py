"""CameraPoller: asks the camera relay how the cameras are, every 5 s.

    poller = CameraPoller("http://127.0.0.1:8090", put).start()
    ...                                   # put(t, CAMERA_TOPIC, data) after each round
    poller.stop()

The relay (bridge/camera_relay/relay.py) is a separate program that runs the cameras and measures
them. This only asks for its numbers, never for video:

    1. POST /check, each round until the relay answers once. The relay opens every camera for about
       2 s and counts its pictures.
    2. Then GET /health: the numbers from that check, or live ones for a camera someone is watching.
       This doesn't open any camera.

Every round sends one message, whether the relay answered or not:

    {"reachable": True,  "error": None, "cameras": {"head/0": {"ok": True, "fps": 30.0, ...}, ...}}
    {"reachable": False, "error": "connection refused", "cameras": {}}

Whether the numbers are good enough is for checkup to say (checkup/rules/cameras.py).
"""

import json
import time
import urllib.error
import urllib.request

from h2_bridge.telemetry.constants import CAMERA_TOPIC
from h2_bridge.telemetry.sources.pollers.periodic import PeriodicPoller

CAMERA_POLL_S = 5.0
CHECK_TIMEOUT_S = 20.0  # a check can take ~10 s
HEALTH_TIMEOUT_S = 2.0


def http_json(method, url, timeout):
    """One request, the answer's JSON. Raises OSError (unreachable, timeout, HTTP error) or ValueError."""
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.load(answer)


class CameraRound:
    """One round: POST /check until one is answered, then GET /health.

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
    """A PeriodicPoller running a CameraRound: put(t, CAMERA_TOPIC, data) once per `every_s`."""
    return PeriodicPoller(CameraRound(relay, fetch), put, every_s, clock, name="camera-poller")


def _why(error):
    """A short reason: 'connection refused', 'timed out', 'HTTP 404', ..."""
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(error, TimeoutError):
        return "timed out"
    text = getattr(error, "strerror", None) or str(error)
    return text.lower() if text else type(error).__name__
