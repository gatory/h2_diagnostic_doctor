"""The microphone in telemetry: the poller's round, the snapshot, a recording, and the drawing. No robot."""

import time
from array import array

import pytest

from fakes import START, FakeSource
from h2_bridge.checkup.engine import Checkup
from h2_bridge.cli.telemetry_sensors_tables import microphone_line
from h2_bridge.parts_reader.microphone import Microphone, read_microphone
from h2_bridge.server.messages import snapshot_message
from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.poll_loop import run
from h2_bridge.telemetry.constants import MIC_TOPIC
from h2_bridge.telemetry.snapshot import SnapshotBuilder
from h2_bridge.telemetry.sources.pollers import microphone as mic_poller
from h2_bridge.telemetry.sources.pollers.microphone import MAX_PACKETS, MicPoller, MicRound

SOUND = {"listening": True, "packets": 3, "level": -35.2, "error": None}


def packet(amplitude):
    return array("h", [amplitude, -amplitude] * 1280).tobytes()


class FakeStream:
    """Stands in for the multicast socket: `waiting` holds the packets that have arrived."""

    def __init__(self):
        self.waiting, self.closed, self.error = [], 0, None

    def close(self):
        self.closed += 1


@pytest.fixture
def stream(monkeypatch):
    stream = FakeStream()

    def join(group, port, local_ip):
        if stream.error:
            raise stream.error
        return stream

    monkeypatch.setattr(mic_poller, "interface_ip", lambda interface: "127.0.0.1")
    monkeypatch.setattr(mic_poller, "join_multicast", join)
    monkeypatch.setattr(mic_poller, "receive", lambda sock, timeout: sock.waiting.pop(0) if sock.waiting else None)
    return stream


# ----- the round -----

def test_the_loudest_packet_since_the_last_round_counts(stream):
    microphone = MicRound("eth10")
    stream.waiting = [packet(100), packet(3277), packet(100)]
    assert microphone.ask() == {"listening": True, "packets": 3, "level": -20.0, "error": None}
    assert microphone.ask() == {"listening": True, "packets": 0, "level": None, "error": None}


def test_listening_is_tried_again_until_the_network_is_there(stream):
    microphone = MicRound("eth10")
    stream.error = OSError("eth10 has no IPv4 address")
    assert microphone.ask() == {"listening": False, "packets": 0, "level": None, "error": "eth10 has no IPv4 address"}
    stream.error = None
    assert microphone.ask()["listening"] is True


def test_a_flood_of_packets_ends_the_round(stream):
    stream.waiting = [packet(1)] * (MAX_PACKETS + 5)
    assert MicRound("eth10").ask()["packets"] == MAX_PACKETS


def test_stopping_the_poller_closes_the_stream(stream):
    got = []
    poller = MicPoller("eth10", lambda *message: got.append(message), every_s=0.001).start()
    deadline = time.monotonic() + 2.0
    while not got and time.monotonic() < deadline:
        time.sleep(0.001)
    poller.stop()
    assert got[0][1] == MIC_TOPIC and stream.closed == 1


# ----- the snapshot and the dashboard's message -----

def build(*extra):
    source = FakeSource(duration=2.0, extra=[Message(START + t, MIC_TOPIC, data) for t, data in extra])
    builder = SnapshotBuilder(source.topics)
    checkup = Checkup(builder)
    run(source, [builder, checkup], poll_secs=0)
    return builder.snapshot(source.now()), checkup


def test_snapshot_and_message_have_the_level():
    snap, checkup = build((1.5, SOUND))
    assert snap.microphone == Microphone(True, 3, -35.2, None, 0.5)
    assert snapshot_message(snap, checkup, live=True)["snapshot"]["microphone"]["level"] == -35.2
    assert MIC_TOPIC not in snap.topics  # the topic rules never judge it


def test_without_the_option_it_is_none():
    assert build()[0].microphone is None


def test_a_wrong_shape_is_listed_as_bad():
    snap, _ = build((1.0, {"level": "loud"}))
    assert snap.microphone is None and MIC_TOPIC in snap.bad


# ----- the line in `telemetry watch` -----

@pytest.mark.parametrize("data, text", [
    (SOUND, "-35"),
    ({**SOUND, "packets": 0, "level": None}, "no sound data"),
    ({"listening": False, "packets": 0, "level": None, "error": "no network"}, "no network"),
])
def test_watch_line(data, text):
    assert text in microphone_line(read_microphone(data, 0.1))
