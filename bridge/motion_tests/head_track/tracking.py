"""Head tracking: the control logic, shared by shadow mode (head_shadow.py) and, later, the real gantry test.

Plain functions and constants, no DDS, no camera: given the person's position in the image and the head's
current angles, decide the head's target angles. Everything in rad and s.

How it steers (proportional control): the camera sits in the head, so turning the head moves the person
toward the image centre. Each new detection sets target = current + SIGN * GAIN * error, where error is the
person's offset from the image centre (-1..1). The command loop then moves toward that target at a capped
speed. A small error (DEADBAND) does nothing, so the head doesn't jitter.
"""

import math

from h2_bridge.robot.joints import BODY_JOINTS

HEAD_PITCH, HEAD_YAW = 29, 30  # LowState_/LowCmd_ slots (robot/joints.py)

# --- Direction: CONFIRMED 2026-11-30 by moving the head by hand (see MEASURED_STOPS) -------------
# Positive yaw turns the head LEFT (left stop +1.74, right stop -1.73).
# A person right of centre (ex > 0) needs a turn to the right, so yaw goes DOWN: sign -1.
YAW_SIGN = -1
# Positive pitch tilts the head DOWN (down stop +0.84, up stop -0.58).
# A person below centre (ey > 0) needs the head to tilt down, so pitch goes UP: sign +1.
PITCH_SIGN = +1

# --- Hard stops measured on our robot, 2026-11-30 --------------------------------------------------
# Head pushed by hand to each end, angle read from rt/lowstate. Nothing may ever be commanded beyond
# these (nor beyond the spec limits in robot/joints.py, whichever is tighter): see hard_limits().
MEASURED_STOPS = {HEAD_YAW: (-1.73, 1.74), HEAD_PITCH: (-0.58, 0.84)}

# --- Tuning ----------------------------------------------------------------------------------------
GAIN = {HEAD_YAW: 0.35, HEAD_PITCH: 0.25}  # rad of target offset for a person at the image edge (error 1)
DEADBAND = 0.06  # |error| below this: hold (about 3 % of the half-width)
MAX_SPEED = 0.4  # rad/s, the most the commanded angle may move (as head_lowcmd.py)

# --- Range: the joint limits minus a margin, and narrower still for the first tests ---------------
MARGIN = 0.15  # rad inside each joint limit (as head_lowcmd.py)
TEST_RANGE = {HEAD_YAW: 0.52, HEAD_PITCH: 0.17}  # about ±30° yaw, ±10° pitch around 0
HOME = {HEAD_YAW: 0.0, HEAD_PITCH: 0.0}  # where the head goes back to when nobody is seen for a while

# --- Timing ----------------------------------------------------------------------------------------
STALE_S = 0.5  # no detection message for this long: hold (the detector or stream stopped)
RETURN_AFTER_S = 3.0  # nobody seen for this long: go back to HOME


def hard_limits(slot):
    """(low, high): the tighter of the spec limits (robot/joints.py) and our MEASURED_STOPS. Never cross these."""
    _, lower, upper = BODY_JOINTS[slot]
    measured_low, measured_high = MEASURED_STOPS[slot]
    return max(lower, measured_low), min(upper, measured_high)


def limits(slot):
    """(low, high) a target may take: inside hard_limits() by MARGIN, and inside TEST_RANGE around 0."""
    low, high = hard_limits(slot)
    return max(low + MARGIN, -TEST_RANGE[slot]), min(high - MARGIN, TEST_RANGE[slot])


def clamp(slot, q):
    """q pulled into limits(): a target beyond them is never produced (cut back to the edge)."""
    low, high = limits(slot)
    return min(max(q, low), high)


def outside_stops(slot, q):
    """True if an angle is beyond hard_limits() or not a number: the head is somewhere it can't safely be."""
    low, high = hard_limits(slot)
    return not math.isfinite(q) or q < low or q > high


def valid_detection(detection):
    """A detection we may act on: a person with finite offsets inside -1..1. Anything else is ignored."""
    if not detection.get("person"):
        return False
    try:
        ex, ey = float(detection["ex"]), float(detection["ey"])
    except (KeyError, TypeError, ValueError):
        return False
    return math.isfinite(ex) and math.isfinite(ey) and abs(ex) <= 1 and abs(ey) <= 1


def target_for(slot, current, error, gain_scale=1.0):
    """Target angle for one head joint from its current angle and the person's offset on that axis.

    gain_scale (0..1) weakens the reaction, e.g. 0.5 for the first gantry runs.
    """
    if abs(error) < DEADBAND:
        return clamp(slot, current)
    sign = YAW_SIGN if slot == HEAD_YAW else PITCH_SIGN
    return clamp(slot, current + sign * GAIN[slot] * gain_scale * error)


def decide(now, detection, detection_at, last_person_at, current, gain_scale=1.0):
    """Head targets {slot: rad} and a short reason, from the newest detection message.

    detection: the newest message from detect_person.py (a dict) or None; detection_at: when it arrived;
    last_person_at: when a person was last seen (or None); current: {slot: rad}, the head's angles now.
    Returns (None, reason) when the head must STOP instead: an angle is beyond the hard stops or not a number
    (a bad reading or a wrong limit; moving would only make it worse).
    """
    bad = [slot for slot, q in current.items() if outside_stops(slot, q)]
    if bad:
        names = ", ".join("yaw" if slot == HEAD_YAW else "pitch" for slot in bad)
        return None, f"head {names} beyond its measured stops -> STOP"
    hold = {slot: clamp(slot, q) for slot, q in current.items()}
    if detection is not None and detection.get("person") and not valid_detection(detection):
        return hold, "bad detection (offset not a number or outside -1..1) -> ignored, hold"
    if detection is None or now - detection_at > STALE_S:
        return hold, "no detections (detector or stream stopped) -> hold"
    if not detection.get("person"):
        if last_person_at is not None and now - last_person_at < RETURN_AFTER_S:
            return hold, "person lost -> hold"
        return dict(HOME), f"nobody for {RETURN_AFTER_S:g} s -> back to centre"
    return {
        HEAD_YAW: target_for(HEAD_YAW, current[HEAD_YAW], detection["ex"], gain_scale),
        HEAD_PITCH: target_for(HEAD_PITCH, current[HEAD_PITCH], detection["ey"], gain_scale),
    }, "tracking"


def step_toward(current, target, dt):
    """Move `current` toward `target` by at most MAX_SPEED * dt (for the command loop)."""
    step = MAX_SPEED * dt
    return current + max(-step, min(step, target - current))


def describe(slot, current, target):
    """'RIGHT'/'LEFT' for yaw, 'DOWN'/'UP' for pitch, or '-' if it wouldn't move (under the sign assumptions)."""
    delta = target - current
    if abs(delta) < 1e-3:
        return "-"
    if slot == HEAD_YAW:
        return "LEFT" if delta > 0 else "RIGHT"
    return "DOWN" if delta > 0 else "UP"
