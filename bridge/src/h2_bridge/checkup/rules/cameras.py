"""Rule about the cameras: the camera relay's numbers (snapshot.cameras), one subject per camera.

The relay (bridge/camera_relay/) opens each camera at startup and counts its pictures; while
someone watches a camera, its numbers are live. The startup result stays the verdict until a newer
one comes (it's the newest thing known), with its age in the message. `jpeg_kb` (what a covered lens
looks like) isn't judged until it has been measured on the robot.
"""

from h2_bridge.checkup import limits
from h2_bridge.checkup.models import Observation, Rule, Status

RELAY = "camera relay"  # the subject for "can't ask": not a camera fault


def check_cameras(snap, memory):
    """Per camera: fail with no picture or a frozen one, warn when slow; warn if the relay can't be asked."""
    cams = snap.cameras
    if cams is None:  # no relay address (or a replay recorded without it)
        return None
    if cams.age_s > limits.CAMERA_RESULT_STALE_S:
        return [Observation(RELAY, Status.WARN, f"no camera result for {cams.age_s:.0f} s")]
    if not cams.reachable:
        return [Observation(RELAY, Status.WARN, f"can't reach the camera relay: {cams.error}")]
    observations = [Observation(RELAY, Status.PASS)]
    for cam in cams.cameras:
        when = "live" if cam.watched else (f"checked {cam.age_s:.0f} s ago" if cam.age_s is not None else "checked")
        if not cam.ok:
            observations.append(Observation(cam.label, Status.FAIL, f"{cam.error or 'no picture'}, {when}"))
        elif cam.frozen:
            observations.append(Observation(cam.label, Status.FAIL, f"picture frozen (identical frames), {when}"))
        elif cam.fps is not None and cam.requested_fps and cam.fps < limits.CAMERA_FPS_OK * cam.requested_fps:
            observations.append(Observation(cam.label, Status.WARN, f"{cam.fps:g} fps of {cam.requested_fps:g}, {when}",
                                            cam.fps, limits.CAMERA_FPS_OK * cam.requested_fps))
        else:
            observations.append(Observation(cam.label, Status.PASS, value=cam.fps))
    return observations


CAMERAS = Rule(
    "cameras", "Cameras working",
    "Each camera sends pictures that change, at least "
    f"{limits.CAMERA_FPS_OK:.0%} of the rate asked for (measured by the camera relay at startup, live while watched).",
    check_cameras, hold_s=0.0, clear_s=0.0,  # a check already sums up ~2 s of pictures
)
