"""All of checkup's rules, in report order.

Rules only judge fields whose meaning is confirmed (docs/robot_findings.md). Never judged: temperatures
(no published limits), and fan_state, bmsstate, mode and the hand IMU temperature (meaning unknown).
"""

from h2_bridge.checkup.rules.cameras import CAMERAS
from h2_bridge.checkup.rules.imus import IMU_AGREEMENT
from h2_bridge.checkup.rules.joints import (
    HAND_ERRORS, HAND_FROZEN, JOINT_FROZEN, JOINT_LIMITS, JOINT_NAN, MOTOR_ERRORS,
)
from h2_bridge.checkup.rules.power import CELL_SPREAD, CHARGE
from h2_bridge.checkup.rules.topics import DROPPED, TOPIC_FLOW

RULES = [
    TOPIC_FLOW,
    DROPPED,
    JOINT_NAN,
    JOINT_LIMITS,
    JOINT_FROZEN,
    HAND_FROZEN,
    MOTOR_ERRORS,
    HAND_ERRORS,
    CELL_SPREAD,
    CHARGE,
    IMU_AGREEMENT,
    CAMERAS,
]
