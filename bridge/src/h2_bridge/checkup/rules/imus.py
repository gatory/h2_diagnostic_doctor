"""The IMU rule: the pelvis and torso IMUs agree, once the waist joints between them are counted in."""

from h2_bridge.checkup import limits
from h2_bridge.checkup.models import Observation, Rule, Status
from h2_bridge.checkup.rules.grading import grade
from h2_bridge.robot.joints import MODE_PR

# The waist joints between the IMUs (slots: robot/joints.py), and which rpy value each one turns.
_WAIST = {"roll": (13, 0), "pitch": (14, 1)}  # axis -> (body slot, rpy index)


def check_imu_agreement(snap, memory):
    """In roll and pitch: warn or fail if the two IMUs differ by more than the waist joint's angle explains.

    Yaw isn't checked, because each IMU's yaw drifts on its own (docs/robot_findings.md). In AB mode
    (mode_pr 1) the waist's q isn't an angle, so there's nothing to compare: no data.
    """
    if not (snap.body and snap.torso_imu) or snap.body.mode_pr != MODE_PR:
        return None
    pelvis, torso = snap.body.imu.rpy, snap.torso_imu.rpy
    observations = []
    for axis, (slot, i) in _WAIST.items():
        waist = snap.body.joints[slot].q
        if waist is None or pelvis[i] is None or torso[i] is None:
            continue  # joint_nan reports a NaN joint
        residual = abs(pelvis[i] - torso[i] + waist)
        subject = f"IMU {axis}"
        status = grade(memory, subject, residual, limits.IMU_RESIDUAL_WARN, limits.IMU_RESIDUAL_FAIL,
                       limits.IMU_RESIDUAL_MARGIN)
        if status == Status.PASS:
            observations.append(Observation(subject, Status.PASS, value=residual))
            continue
        limit = limits.IMU_RESIDUAL_FAIL if status == Status.FAIL else limits.IMU_RESIDUAL_WARN
        observations.append(Observation(subject, status,
                                        f"pelvis and torso disagree by {residual:.3f} rad beyond the waist joint",
                                        residual, limit))
    return observations or None


IMU_AGREEMENT = Rule(
    "imu_agreement", "Body IMUs agree",
    f"pelvis - torso in roll and pitch matches the waist joints to within {limits.IMU_RESIDUAL_WARN} rad "
    f"(fail at {limits.IMU_RESIDUAL_FAIL}).",
    # Their messages arrive a few ms apart, so in fast motion they can differ for a moment.
    check_imu_agreement, hold_s=1.0, clear_s=1.0,
)
