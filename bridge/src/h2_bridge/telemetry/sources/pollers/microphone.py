"""MicPoller: measures how loud the robot's microphone is, twice a second.

    poller = MicPoller("eth10", put).start()
    ...                                   # put(t, MIC_TOPIC, data) after each round
    poller.stop()

The sound is a multicast stream, not a DDS topic (robot/sensors.py, MIC_*). Each round takes the packets
that arrived since the last one and sends one message:

    {"listening": True,  "packets": 3, "level": -35.2, "error": None}
    {"listening": True,  "packets": 0, "level": None,  "error": None}    # no sound: switched off, or broken
    {"listening": False, "packets": 0, "level": None,  "error": "..."}   # couldn't listen; tries again next round

`level` is the loudest packet's, so a short word still shows. Only the level is sent, never the sound:
otherwise recordings would contain people's voices.
"""

import time

from h2_bridge.robot.sensors import MIC_GROUP, MIC_PORT
from h2_bridge.telemetry.microphone.sound_level import level_dbfs
from h2_bridge.telemetry.constants import MIC_TOPIC
from h2_bridge.telemetry.sources.pollers.periodic import PeriodicPoller
from h2_bridge.utils.multicast import interface_ip, join_multicast, receive

MIC_POLL_S = 0.5  # ~3 packets
MAX_PACKETS = 100  # per round (~3 are normal), so a flood can't keep a round going forever


class MicRound:
    """One round: join the stream if needed, then measure what arrived.

    Parameters
    ----------
    interface : str
        Network interface the stream arrives on, e.g. "eth10".
    """

    topic = MIC_TOPIC

    def __init__(self, interface):
        self._interface = interface
        self._sock = None

    def ask(self):
        try:
            if self._sock is None:
                self._sock = join_multicast(MIC_GROUP, MIC_PORT, interface_ip(self._interface))
            levels = []
            while len(levels) < MAX_PACKETS and (packet := receive(self._sock, timeout=0)) is not None:
                levels.append(level_dbfs(packet))
        except OSError as e:
            self.close()  # join again next round: the network may come up after the bridge does
            return {"listening": False, "packets": 0, "level": None, "error": e.strerror or str(e)}
        return {"listening": True, "packets": len(levels), "level": round(max(levels), 1) if levels else None,
                "error": None}

    def close(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None


def MicPoller(interface, put, every_s=MIC_POLL_S, clock=time.time):  # noqa: N802 (named like the class it returns)
    """A PeriodicPoller running a MicRound: put(t, MIC_TOPIC, data) once per `every_s`."""
    return PeriodicPoller(MicRound(interface), put, every_s, clock, name="mic-poller")
