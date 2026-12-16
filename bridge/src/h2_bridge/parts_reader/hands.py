"""The Dex5 hands: HandState_ data -> the 20 motor slots by name (robot/joints.py), pads, power, IMU."""

from dataclasses import dataclass

from h2_bridge.parts_reader.imu import Imu, read_imu
from h2_bridge.robot import joints


@dataclass(frozen=True)
class HandMotor:
    slot: int
    name: str
    q: float | None
    dq: float | None
    tau: float | None
    temperature: int | None  # None for the position-only thumb slots
    mode: int
    motorstate: int
    lower: float  # rad, the spec range (robot/joints.py); full curl reads within ~0.035 of it
    upper: float


@dataclass(frozen=True)
class Hand:
    side: str  # "left" / "right"
    motors: tuple  # of HandMotor, slots 0..19 in order
    pad_max: tuple  # the highest reading of each of the 16 pressure pads
    error: tuple  # [0, 0] on a healthy hand
    power_v: float | None
    power_a: float | None
    system_v: float | None
    imu: Imu


def read_hand(hand, side):
    """A HandState_ dict -> Hand: the 20 motor slots by name, and each pressure pad's highest reading."""
    motors = []
    for slot, (name, lower, upper, position_only) in enumerate(joints.HAND_JOINTS):
        m = hand["motor_state"][slot]
        temperature = None if position_only else m["temperature"][0]
        motors.append(HandMotor(slot, name, m["q"], m["dq"], m["tau_est"], temperature, m["mode"], m["motorstate"],
                                lower, upper))
    pad_max = tuple(max(pad["pressure"]) for pad in hand["press_sensor_state"])
    return Hand(side, tuple(motors), pad_max, tuple(hand["error"]), hand["power_v"], hand["power_a"],
                hand["system_v"], read_imu(hand["imu_state"]))
