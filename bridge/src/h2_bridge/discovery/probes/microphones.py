"""The microphones probe: is the microphone stream on the network, and what does it look like?

    run(settings) -> MicScan
    load(data)    -> MicScan

The H2's microphone array is on PC1, which sends its audio as UDP multicast (robot/sensors.py MIC_*),
not over DDS. The probe joins the group on settings.interface for LISTEN_S and counts packets and
their size: from that, the packet rate and the sample rate. **It keeps no audio**: recordings
contain voices.

No packets doesn't mean no microphone: PC1 sends nothing in close interaction mode (remote L1+L2).
The note says so. Only a broken probe raises (the interface has no IPv4 address, say).
"""

import time
from collections import Counter
from dataclasses import dataclass

from h2_bridge.discovery.models import Probe
from h2_bridge.robot.sensors import MIC_CHANNELS, MIC_GROUP, MIC_NAME, MIC_PORT, MIC_SAMPLE_BYTES
from h2_bridge.utils.multicast import interface_ip, join_multicast, receive


# ----- Result -----
@dataclass(frozen=True)
class MicStream:
    """One microphone stream, listened to for a moment. Only counted: no audio is kept."""

    name: str  # "microphone array (PC1)"
    address: str  # "239.168.123.161:5555"
    listened_s: float
    packets: int
    packet_bytes: int | None  # the most common packet size; None if nothing came
    packets_per_s: float | None
    sample_rate: int | None  # from bytes per second, for the stream's known format (robot/sensors.py)
    note: str  # NO_PACKETS if nothing came, else ""


@dataclass(frozen=True)
class MicScan:
    """What the microphones probe heard."""

    interface: str
    local_ip: str  # the interface's address, used to join the stream
    streams: tuple = ()  # of MicStream


LISTEN_S = 2.0  # ~12 packets when the stream is on (one per ~160 ms)
NO_PACKETS = "no packets: microphone off? (close interaction mode sends nothing; remote L1+L2 switches)"


def count_packets(recv, listen_s, clock=time.monotonic):
    """Call recv(timeout) -> packet bytes (None on timeout) for `listen_s`; returns the sizes, in order."""
    sizes = []
    deadline = clock() + listen_s
    while (left := deadline - clock()) > 0:
        packet = recv(left)
        if packet is not None:
            sizes.append(len(packet))   
    return sizes


def describe_stream(name, address, sizes, listen_s):
    """A MicStream from the packet sizes heard in `listen_s` (pure: the numbers only)."""
    if not sizes:
        return MicStream(name, address, listen_s, 0, None, None, None, NO_PACKETS)
    per_s = len(sizes) / listen_s
    sample_rate = round(sum(sizes) / listen_s / (MIC_SAMPLE_BYTES * MIC_CHANNELS))
    return MicStream(name, address, listen_s, len(sizes), Counter(sizes).most_common(1)[0][0],
                     round(per_s, 2), sample_rate, "")


def run(settings, listen_s=LISTEN_S):
    """Join the microphone stream on settings.interface for `listen_s` and describe it."""
    local_ip = interface_ip(settings.interface)
    with join_multicast(MIC_GROUP, MIC_PORT, local_ip) as sock:
        sizes = count_packets(lambda timeout: receive(sock, timeout), listen_s)  # counted, then dropped
    stream = describe_stream(MIC_NAME, f"{MIC_GROUP}:{MIC_PORT}", sizes, listen_s)
    return MicScan(settings.interface, local_ip, (stream,))


def load(data):
    return MicScan(**{**data, "streams": tuple(MicStream(**m) for m in data["streams"])})


PROBE = Probe("microphones", run, load)
