"""The body: LowState_ data -> the 31 used joints by name (robot/joints.py), and the pelvis IMU."""

from dataclasses import dataclass

from h2_bridge.parts_reader.imu import Imu, read_imu
from h2_bridge.robot import joints


@dataclass(frozen=True)
class Joint:
    """One body joint (LowState_.motor_state[slot]) by name, with its limits from robot/joints.py."""

    slot: int
    name: str
    q: float | None  # rad; None if the robot sent NaN/inf
    dq: float | None
    tau: float | None  # tau_est
    temperatures: tuple  # 2 sensors, meaning unconfirmed
    mode: int
    motorstate: int  # error bits; 0 on a healthy robot
    lower: float  # rad
    upper: float  # rad


@dataclass(frozen=True)
class Body:
    joints: tuple  # of Joint, slots 0..30 in order
    imu: Imu  # the pelvis IMU (inside LowState_)
    mode_machine: int
    mode_pr: int
    tick: int


def read_body(lowstate):
    """A LowState_ dict -> Body: the 31 used slots by name (slots 31..34 are unused)."""
    body = []
    for slot, (name, lower, upper) in enumerate(joints.BODY_JOINTS):
        m = lowstate["motor_state"][slot]
        body.append(Joint(slot, name, m["q"], m["dq"], m["tau_est"], tuple(m["temperature"]),
                          m["mode"], m["motorstate"], lower, upper))
    return Body(tuple(body), read_imu(lowstate["imu_state"]),
                lowstate["mode_machine"], lowstate["mode_pr"], lowstate["tick"])
