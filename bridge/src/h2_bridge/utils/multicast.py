"""Receive a UDP multicast stream on one network interface (the robot's microphone is sent this way).

    with join_multicast(MIC_GROUP, MIC_PORT, interface_ip("eth10")) as sock:
        packet = receive(sock, timeout=1.0)   # bytes, or None if nothing came
"""

import fcntl
import socket
import struct

RECV_BYTES = 65535  # the largest UDP packet: a smaller buffer silently cuts packets (docs/VOICE.md)
SIOCGIFADDR = 0x8915  # Linux ioctl: an interface's IPv4 address


def interface_ip(interface):
    """IPv4 address of `interface` (joining a group needs the local address on that network). OSError if it has none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            packed = fcntl.ioctl(s.fileno(), SIOCGIFADDR, struct.pack("256s", interface[:15].encode()))
        except OSError as e:
            raise OSError(f"{interface} has no IPv4 address ({e})") from None
    return socket.inet_ntoa(packed[20:24])


def join_multicast(group, port, local_ip):
    """A UDP socket that receives `group`:`port` on the interface with `local_ip`. Close it when done."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # another program may be listening too
        sock.bind(("", port))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(group) + socket.inet_aton(local_ip))
    except OSError:
        sock.close()
        raise
    return sock


def receive(sock, timeout):
    """The next packet's bytes, or None if none came within `timeout` seconds."""
    sock.settimeout(timeout)
    try:
        return sock.recv(RECV_BYTES)
    except (TimeoutError, BlockingIOError):  # BlockingIOError: timeout 0, take only what's already here
        return None
