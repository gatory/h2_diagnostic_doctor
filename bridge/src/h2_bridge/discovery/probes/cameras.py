"""The cameras probe: which cameras there are, from two read-only sources.

    run(settings) -> CameraScan
    load(data)    -> CameraScan

1. The camera relay (bridge/camera_relay/, a separate program), if it answers: GET /cameras (its
   cameras and labels) and GET /health (the last measurement of each). Never POST /check: that
   opens the cameras. The relay is the only way to see the wrist cameras, which are on PC2.
2. The Thor's own video devices, read from /sys/class/video4linux/ without opening them. Only on
   the Thor: another computer's devices (a laptop's webcam) aren't the robot's cameras.

Either source can be missing; the result says why (relay not running, not on the Thor). Only a
broken probe raises.
"""

import json
import os
import urllib.request
from dataclasses import dataclass

from h2_bridge.discovery.models import Probe
from h2_bridge.robot.sensors import THOR_VIDEO_DEVICES


# ----- Result -----
@dataclass(frozen=True)
class CameraSeen:
    """One camera, as the relay or the device list sees it. Unknown numbers are None."""

    name: str  # the relay's name ("head/0") or the device's ("video0")
    label: str  # "left eye" (relay), or what the device list knows about it
    source: str  # "relay" | "devices"
    device: str | None = None  # "/dev/video0" (devices only)
    driver_name: str | None = None  # the device's own name from the kernel (devices only)
    ok: bool | None = None  # the relay's last measurement; None: never measured
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    note: str = ""  # e.g. "never checked", the relay's error, "frozen"


@dataclass(frozen=True)
class CameraScan:
    """What the cameras probe found: the relay's cameras and the Thor's video devices."""

    relay_url: str | None  # None: not asked
    relay_answered: bool
    relay_note: str  # why it didn't answer, or "fake cameras"; "" when all is plain
    devices_listed: bool  # False off the Thor (this computer's cameras aren't the robot's)
    devices_note: str
    cameras: tuple = ()  # of CameraSeen: the relay's first, then the devices


RELAY_TIMEOUT_S = 2.0  # /cameras and /health answer at once
SYS_VIDEO_DIR = "/sys/class/video4linux"  # one folder per video device: name, index, device/driver
USB_CAMERA_DRIVER = "uvcvideo"  # gives each USB camera a second node (index 1) that has no pictures
JETSON_MARK = "/etc/nv_tegra_release"  # present on NVIDIA Jetson (the Thor); how the probe knows where it runs


# ----- Relay -----
def _http_json(url, timeout=RELAY_TIMEOUT_S):
    """GET `url`, its JSON. Raises OSError (unreachable, timeout, HTTP error) or ValueError (not JSON)."""
    with urllib.request.urlopen(url, timeout=timeout) as answer:
        return json.load(answer)


def _relay_camera(entry, numbers):
    """One relay camera: its /cameras entry plus its /health numbers (None: never measured)."""
    if numbers is None:
        return CameraSeen(entry["name"], entry.get("label", ""), "relay", note="never checked")
    notes = [n for n in (numbers.get("error"), "frozen" if numbers.get("frozen") else None) if n]
    return CameraSeen(entry["name"], entry.get("label", ""), "relay", ok=numbers.get("ok"),
                      width=numbers.get("width"), height=numbers.get("height"), fps=numbers.get("fps"),
                      note=", ".join(notes))


def _ask_relay(relay_url, fetch):
    """(answered, note, [CameraSeen]) from the relay at `relay_url`."""
    if not relay_url:
        return False, "not asked", []
    try:
        listed = fetch(f"{relay_url}/cameras")
        health = fetch(f"{relay_url}/health")
    except (OSError, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        return False, f"relay not answering at {relay_url} ({reason}): wrist cameras (PC2) can't be seen", []
    measured = health.get("cameras") or {}
    cameras = [_relay_camera(entry, measured.get(entry["name"])) for entry in listed.get("cameras", [])]
    return True, "fake cameras (relay --fake)" if listed.get("fake") else "", cameras


# ----- Devices -----
def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _driver_of(folder):
    """The kernel module behind a video device ("uvcvideo", "tegra-camrtc-capture-vi"), or None."""
    target = os.path.realpath(os.path.join(folder, "device", "driver"))
    return os.path.basename(target) if os.path.isdir(target) else None


def _is_usb_metadata_node(folder):
    # The index only means "second node" for USB cameras: on the Thor one capture driver numbers all
    # its cameras and parts together, so the cameras are index 0, 6, 8, 10.
    return _driver_of(folder) == USB_CAMERA_DRIVER and (_read(os.path.join(folder, "index")) or "0") != "0"


def _list_devices(sys_dir):
    """The video devices (videoN, not the v4l-subdev parts) in `sys_dir` as CameraSeen, by name.
    A USB camera's metadata node is left out."""
    cameras = []
    for name in sorted(os.listdir(sys_dir)) if os.path.isdir(sys_dir) else []:
        folder = os.path.join(sys_dir, name)
        if not name.startswith("video") or _is_usb_metadata_node(folder):
            continue
        cameras.append(CameraSeen(name, THOR_VIDEO_DEVICES.get(name, "unknown device"), "devices",
                                  device=f"/dev/{name}", driver_name=_read(os.path.join(folder, "name"))))
    return cameras


# ----- Probe -----
def run(settings, fetch=_http_json, sys_dir=SYS_VIDEO_DIR, on_thor=None):
    """Ask the relay (settings.relay_url) and, on the Thor, list the video devices.
    fetch / sys_dir / on_thor are for tests (on_thor None: look for JETSON_MARK)."""
    answered, relay_note, cameras = _ask_relay(settings.relay_url, fetch)
    if on_thor is None:
        on_thor = os.path.exists(JETSON_MARK)
    if on_thor:
        devices = _list_devices(sys_dir)
        devices_note = "" if devices else f"no video devices in {sys_dir}"
    else:
        devices, devices_note = [], "only on the Thor (this computer's cameras aren't the robot's)"
    return CameraScan(settings.relay_url, answered, relay_note, on_thor, devices_note, tuple(cameras + devices))


def load(data):
    return CameraScan(**{**data, "cameras": tuple(CameraSeen(**c) for c in data["cameras"])})


PROBE = Probe("cameras", run, load)
