"""The microphone: the microphone poller's data (MIC_TOPIC, telemetry/sources/pollers/microphone.py) -> Microphone."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Microphone:
    """How loud the microphone was since the message before. No sound isn't always a fault: it can be switched off."""

    listening: bool  # the bridge could join the stream
    packets: int  # arrived since the message before; 0: switched off (close interaction mode) or broken
    level: float | None  # the loudest packet, in dBFS (0 = loudest possible, speech about -35 to -22); None without packets
    error: str | None  # why it couldn't listen
    age_s: float  # since this message, on the source's clock: grows if the poller stops


def read_microphone(data, age_s):
    """A MIC_TOPIC message's data (sources/pollers/microphone.py) -> Microphone."""
    level = data["level"]
    return Microphone(bool(data["listening"]), int(data["packets"]), None if level is None else float(level),
                      data["error"], age_s)
