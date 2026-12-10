"""CORE_TOPICS: the topics telemetry subscribes to by default (name -> TopicSpec).

Each has its SDK class and the rate measured on the Thor, so `watch` can compare
against it. Facts about the robot itself (joints, sensors) live in h2_bridge.robot.
"""

from unitree_sdk2py.idl.unitree_hg.msg.dds_ import (
    BmsState_,
    HandState_,
    IMUState_,
    LowState_,
    MainBoardState_,
)

from h2_bridge.telemetry.models import TopicSpec

# Note uses low frequency copy for better computation optimization
_CORE = [
    TopicSpec("rt/lf/lowstate", LowState_, 20.0),  # body: 31 joints, pelvis IMU
    TopicSpec("rt/lf/secondary_imu", IMUState_, 20.0),  # torso IMU (above the waist)
    TopicSpec("rt/lf/bmsstate", BmsState_, 20.0),  # battery
    TopicSpec("rt/lf/mainboardstate", MainBoardState_, 20.0),  # main board temperatures, fans
    TopicSpec("rt/dex5/left/state", HandState_, 100.0),  # left hand: motors, pressure pads
    TopicSpec("rt/dex5/right/state", HandState_, 100.0),  # right hand: motors, pressure pads
]
CORE_TOPICS = {spec.name: spec for spec in _CORE}  # name -> TopicSpec

# Not a DDS topic: the live source's FSM poller (sources/fsm_poller.py) asks the robot for its
# FSM state about once a second and hands each answer out as a message on this name, so the
# snapshot, the recorder and a replay treat it like any other message. Kept out of CORE_TOPICS
# on purpose: topic checks (rates, dropped) are for DDS topics; whether the robot answered is in
# the message itself. "h2doctor/" (not "rt/") so it's never mistaken for one of the robot's topics.
FSM_TOPIC = "h2doctor/fsm"

# Not a DDS topic either: the live source's camera poller (sources/camera_poller.py) asks the camera
# relay (bridge/camera_relay/) how the cameras are, about every 5 s, and hands each answer out on
# this name. Kept out of CORE_TOPICS for the same reason as FSM_TOPIC.
CAMERA_TOPIC = "h2doctor/cameras"
