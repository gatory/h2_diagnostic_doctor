"""One IMU: IMUState_ data (the pelvis IMU in LowState_, a hand's in HandState_, rt/lf/secondary_imu)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Imu:
    rpy: tuple  # rad
    gyro: tuple  # rad/s
    accel: tuple  # m/s²
    temperature: int  # unit unconfirmed (hand IMUs read ~6500, body ones ~80)


def read_imu(imu):
    """An IMUState_ dict (secondary_imu, or the imu_state inside LowState_ / HandState_)."""
    return Imu(tuple(imu["rpy"]), tuple(imu["gyroscope"]), tuple(imu["accelerometer"]), imu["temperature"])
