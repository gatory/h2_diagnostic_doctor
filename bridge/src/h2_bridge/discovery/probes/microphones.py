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

import fcntl
import socket
import struct
import time
from collections import Counter
from dataclasses import dataclass

from h2_bridge.discovery.models import Probe
from h2_bridge.robot.sensors import MIC_CHANNELS, MIC_GROUP, MIC_PORT, MIC_SAMPLE_BYTES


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
    note: str  # e.g. "no packets: microphone off? (close interaction mode, L1+L2)"


@dataclass(frozen=True)
class MicScan:
    """What the microphones probe heard."""

    interface: str
    local_ip: str  # the interface's address, used to join the stream
    streams: tuple = ()  # of MicStream


LISTEN_S = 2.0  # ~12 packets when the stream is on (one per ~160 ms)
RECV_BYTES = 65535  # a smaller buffer cuts packets (docs/voice.md)
SIOCGIFADDR = 0x8915  # Linux ioctl: an interface's IPv4 address
NO_PACKETS = "no packets: microphone off? (close interaction mode sends nothing; remote L1+L2 switches)"


def _interface_ip(interface):
    """IPv4 address of `interface` (joining the group needs the local address on the robot's network)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            packed = fcntl.ioctl(s.fileno(), SIOCGIFADDR, struct.pack("256s", interface[:15].encode()))
        except OSError as e:
            raise OSError(f"{interface} has no IPv4 address ({e})") from None
    return socket.inet_ntoa(packed[20:24])


def _join(group, port, local_ip):
    """A UDP socket that receives `group`:`port` on the interface with `local_ip`."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # listen.py may be listening too
    sock.bind(("", port))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(local_ip))
    return sock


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
    local_ip = _interface_ip(settings.interface)
    sock = _join(MIC_GROUP, MIC_PORT, local_ip)

    def recv(timeout):
        sock.settimeout(timeout)
        try:
            return sock.recv(RECV_BYTES)  # counted, then dropped: no audio is kept
        except socket.timeout:
            return None

    try:
        sizes = count_packets(recv, listen_s)
    finally:
        sock.close()
    stream = describe_stream("microphone array (PC1)", f"{MIC_GROUP}:{MIC_PORT}", sizes, listen_s)
    return MicScan(settings.interface, local_ip, (stream,))


def load(data):
    return MicScan(**{**data, "streams": tuple(MicStream(**m) for m in data["streams"])})


PROBE = Probe("microphones", run, load)
