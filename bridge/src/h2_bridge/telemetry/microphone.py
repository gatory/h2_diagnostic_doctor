"""The robot's microphone, live: how loud it is and how many packets arrive. Used by `telemetry microphone`.

    meter = MicMeter()
    meter.add(packet, time.monotonic())      # one multicast packet (robot/sensors.py MIC_*)
    meter.level                              # -35.2 (dBFS: 0 is the loudest possible, speech ~-35, a quiet room ~-55)
    meter.silent_s(time.monotonic())         # 0.1: seconds since the last packet

Nothing is kept but the numbers: the sound contains people's voices.
"""

import math
from array import array

from h2_bridge.robot.sensors import MIC_SAMPLE_BYTES
from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.rate_meter import RateMeter

FULL_SCALE = 32768  # the largest 16-bit sample
QUIETEST_DBFS = -90.0  # about the smallest level 16 bits can hold: used for pure silence, whose log doesn't exist

_STREAM = "microphone"  # its name in the RateMeter


def level_dbfs(packet):
    """How loud a packet of 16-bit samples is (its RMS), in dBFS, from QUIETEST_DBFS up to 0."""
    samples = array("h", packet[: len(packet) // MIC_SAMPLE_BYTES * MIC_SAMPLE_BYTES])
    if not samples:
        return QUIETEST_DBFS
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return max(QUIETEST_DBFS, 20 * math.log10(rms / FULL_SCALE)) if rms else QUIETEST_DBFS


class MicMeter:
    """Level and packet rate of the microphone stream.

    Attributes
    ----------
    packets : int
        Packets so far.
    level, loudest : float | None
        The newest packet's level and the highest so far, in dBFS. None before the first packet.
    """

    def __init__(self):
        self.packets = 0
        self.level = None
        self.loudest = None
        self._rate = RateMeter()
        self._started = None
        self._last = None

    def start(self, now):
        """Start counting silence from `now` (seconds, any steady clock)."""
        self._started = now

    def add(self, packet, now):
        self.packets += 1
        self.level = level_dbfs(packet)
        self.loudest = self.level if self.loudest is None else max(self.loudest, self.level)
        self._last = now
        self._rate.add([Message(now, _STREAM, None)])

    def packets_per_s(self, now):
        return self._rate.hz(_STREAM, now)

    def silent_s(self, now):
        """Seconds since the last packet, or since start() if none came yet."""
        since = self._last if self._last is not None else self._started
        return 0.0 if since is None else now - since
