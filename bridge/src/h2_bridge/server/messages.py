"""What the server sends: one Snapshot plus checkup's verdicts, as JSON-safe data.

This is the contract between the bridge and the dashboard. The snapshot message is
sent many times a second, always complete (never a diff), so a browser that connects
late is up to date with the first message it gets. The other kind, "reply", answers
one browser's command, to it alone (control/requests.py has both command and reply).

    {"type": "snapshot",
     "protocol": 1,
     "source": "live" | "replay",
     "t": 1795799761.78,                      # the source's clock (recording time on a replay)
     "snapshot": {                            # telemetry.snapshot.Snapshot, field for field
        "topics": {"rt/lf/lowstate": {"name": ..., "hz": 20.1, "expected_hz": 20.0, ...}, ...},
        "body": {"joints": [{"slot": 0, "name": "L_hip_pitch", "q": 0.12, "lower": ..., "upper": ...,
                             ...}, ...],
                 "imu": {...}, "mode_machine": 6, "mode_pr": 0, "tick": ...} | null,
        "torso_imu": {...} | null,
        "hands": {"left": {...} | null, "right": {...} | null},
        "battery": {...} | null,
        "board": {...} | null,
        "fsm": {"fsm_id": 4, "name": "FixStand", "gear": "ready", "answered": true,
                "code": 0, "age_s": 0.4} | null,   # the robot's FSM state, asked ~1 Hz (live only)
        "remote": {"connected": true, "buttons": ["L1"], "lx": 0.0, "rx": 0.0, "ry": 0.0,
                   "l2": 0.0, "ly": 0.0} | null,   # the controller (robot/remote.py), from rt/lf/lowstate
        "cameras": {"reachable": true, "error": null, "age_s": 1.2,
                    "cameras": [{"name": "head/0", "label": "left eye", "ok": true, "fps": 30.0,
                                 "requested_fps": 30, "width": 640, "height": 496, "frozen": false,
                                 "jpeg_kb": 24.3, "watched": false, "error": null, "age_s": 61.0}, ...]}
                   | null,                    # the camera relay's numbers (server live --relay only)
        "microphone": {"listening": true, "packets": 3, "level": -35.2, "error": null, "age_s": 0.2}
                      | null,                 # how loud it is, never the sound (server live --microphone only)
        "bad": ["rt/lf/bmsstate"]},           # topics whose newest message had an unexpected shape
     "checkup": {
        "now": "pass" | "warn" | "fail",      # the worst finding counting right now (pass if none)
        "worst": "pass" | "warn" | "fail" | "no data",   # the worst of the whole run
        "running_s": 4.2,                     # how long checkup has judged, on the source's clock
        "preflight_s": 10.0,                  # PREFLIGHT_S: how long before its verdict counts
        "preflight": true,                    # running_s < preflight_s: show "Preflight...", not a verdict
        "findings": [{"rule": "joint_limits", "subject": "L_knee", "status": "warn",
                      "message": "...", "value": -0.118, "limit": -0.087, "since": ...}, ...]},
     "controls": {                            # the Features tab's controls (CommandDesk.state()), or null
        "enabled": true,                      # commands accepted: a live bridge (false on a replay)
        "off_reason": null | "...",           # why not, in words
        "busy": 0,                            # commands waiting or running
        "volume": {"value": 60, "code": 0, "age_s": 1.2} | null,   # asked every 2 s; value = last good
        "led": [0, 0, 255] | null}}           # last set through the bridge (can't be read back)

A part of the snapshot is null before its first message. Every number is finite
or null: NaN/inf become null, since JSON has no NaN (a browser's JSON.parse rejects it).
Bump PROTOCOL when a field is renamed or removed (adding one doesn't need it).
"""

import dataclasses
import math

from h2_bridge.checkup.limits import PREFLIGHT_S
from h2_bridge.checkup.models import Status

PROTOCOL = 1


def snapshot_message(snap, checkup, live, controls=None):
    """The message for one Snapshot and the Checkup that judged it (plain dicts, lists, numbers).
    controls: CommandDesk.state(), or None."""
    snapshot = _clean(dataclasses.asdict(snap))
    del snapshot["t"]  # it's at the top level
    snapshot["bad"] = sorted(snap.bad)
    findings = checkup.findings()  # worst first
    running = 0.0 if checkup.started is None else checkup.last - checkup.started
    return {
        "type": "snapshot",
        "protocol": PROTOCOL,
        "source": "live" if live else "replay",
        "t": _clean(snap.t),
        "snapshot": snapshot,
        "checkup": {
            "now": findings[0].status.value if findings else Status.PASS.value,
            "worst": checkup.overall().value,
            "running_s": _clean(running),
            "preflight_s": PREFLIGHT_S,
            "preflight": running < PREFLIGHT_S,
            "findings": [_clean(dataclasses.asdict(f)) for f in findings],
        },
        "controls": _clean(controls),
    }


def _clean(value):
    """Make `value` JSON-safe: tuples/sets -> lists, NaN/inf -> None, enums -> their value."""
    if isinstance(value, Status):
        return value.value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_clean(item) for item in value]
    return value
