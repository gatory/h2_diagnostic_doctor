"""The cameras: the camera poller's data (CAMERA_TOPIC, telemetry/sources/pollers/cameras.py) -> Cameras."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CameraHealth:
    """One camera, as the camera relay measured it (bridge/camera_relay/relay.py). Facts, not verdicts."""

    name: str  # the relay's path: "head/0" (left eye), "head/1", "wrist/0" (left wrist), "wrist/1"
    label: str  # "left eye"
    ok: bool  # pictures arrived
    fps: float | None  # pictures per second it measured
    requested_fps: float | None  # what the relay asks the camera for (head 30, wrist 15)
    width: int | None
    height: int | None
    frozen: bool  # the last pictures were identical byte for byte
    jpeg_kb: float | None  # average picture size; recorded to learn what a covered lens gives, not judged
    watched: bool  # measured from a viewer's live stream, not a check
    error: str | None  # the capture program's last error line, if it failed
    age_s: float | None  # since it was measured, on the source's clock


@dataclass(frozen=True)
class Cameras:
    """The camera poller's newest message (CAMERA_TOPIC): did the relay answer, and its numbers."""

    reachable: bool  # the relay answered
    error: str | None  # why not ("connection refused", "timed out", ...)
    cameras: tuple  # of CameraHealth, in the relay's order; a camera never checked yet is left out
    age_s: float  # since this message, on the source's clock: grows if the poller stops


def read_cameras(data, now, age_s):
    """A CAMERA_TOPIC message's data (sources/pollers/cameras.py) -> Cameras."""
    cameras = []
    for name, c in data["cameras"].items():
        if c is None:  # the relay hasn't checked this one yet
            continue
        checked_at = c.get("checked_at")
        cameras.append(CameraHealth(
            name, c["label"], bool(c["ok"]), c.get("fps"), c.get("requested_fps"), c.get("width"), c.get("height"),
            bool(c.get("frozen")), c.get("jpeg_kb"), bool(c.get("watched")), c.get("error"),
            None if checked_at is None else max(0.0, now - checked_at),
        ))
    return Cameras(bool(data["reachable"]), data.get("error"), tuple(cameras), age_s)
