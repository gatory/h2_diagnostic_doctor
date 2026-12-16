"""The camera rule: judges what the camera relay measured (snapshot.cameras), one subject per camera.

The bridge asks the relay to check the cameras once, at the start, and that result counts until a newer one
comes. While someone watches a camera, its numbers are live. The picture size (`jpeg_kb`) isn't judged: we
haven't measured what a covered lens gives.
"""

from h2_bridge.checkup import limits
from h2_bridge.checkup.models import Observation, Rule, Status

RELAY = "camera relay"  # the subject when the relay is the problem, not a camera


def check_cameras(snap, memory):
    """Per camera: fail with no picture or a frozen one, warn when slow; warn if the relay can't be asked."""
    cams = snap.cameras
    if cams is None:  # not asked, no answer yet, or a recording without camera data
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
    f"{limits.CAMERA_FPS_OK:.0%} of the rate asked for (measured once at the start, or live while someone watches).",
    check_cameras, hold_s=0.0, clear_s=0.0,  # a check already sums up ~2 s of pictures
)
