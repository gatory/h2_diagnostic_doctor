"""CORE_TOPICS: the topics telemetry subscribes to by default (name -> TopicSpec).

Each has its SDK class and the rate measured on the Thor, so `watch` can compare
against it. Their names are in constants.py. Facts about the robot itself (joints, sensors) live in h2_bridge.robot.
"""

from unitree_sdk2py.idl.unitree_hg.msg.dds_ import (
    BmsState_,
    HandState_,
    IMUState_,
    LowState_,
    MainBoardState_,
)

from h2_bridge.telemetry.models import TopicSpec
from h2_bridge.telemetry.constants import BATTERY, HANDS, LOWSTATE, MAIN_BOARD, TORSO_IMU

_CORE = [
    TopicSpec(LOWSTATE, LowState_, 20.0),  # body: 31 joints, pelvis IMU
    TopicSpec(TORSO_IMU, IMUState_, 20.0),  # above the waist
    TopicSpec(BATTERY, BmsState_, 20.0),
    TopicSpec(MAIN_BOARD, MainBoardState_, 20.0),  # temperatures, fans
    TopicSpec(HANDS["left"], HandState_, 100.0),  # motors, pressure pads
    TopicSpec(HANDS["right"], HandState_, 100.0),
]
CORE_TOPICS = {spec.name: spec for spec in _CORE}  # name -> TopicSpec
