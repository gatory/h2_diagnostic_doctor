"""`telemetry microphone` and `telemetry cameras`: the level, the listen page, and both commands. No robot."""

import contextlib
import math
import urllib.error
import urllib.request
from array import array

import pytest

from h2_bridge.cli import telemetry_sensors
from h2_bridge.cli.root_parser import cli
from h2_bridge.telemetry.microphone.listen_page import LISTENER_QUEUE, ListenPage
from h2_bridge.telemetry.microphone.sound_level import QUIETEST_DBFS, MicMeter, level_dbfs
from h2_bridge.telemetry.sources.pollers import cameras as camera_poller
from h2_bridge.utils import multicast


def tone(amplitude, samples=2560):
    """One microphone packet: a sine wave."""
    return array("h", (round(amplitude * math.sin(i / 5)) for i in range(samples))).tobytes()


# ----- the level -----

def test_level_of_loud_quiet_and_silent_packets():
    assert level_dbfs(tone(32767)) == pytest.approx(-3.0, abs=0.1)  # a full-scale sine's RMS
    assert level_dbfs(tone(3277)) == pytest.approx(-23.0, abs=0.1)  # 10x smaller: 20 dB less
    assert level_dbfs(bytes(5120)) == QUIETEST_DBFS
    assert level_dbfs(b"") == level_dbfs(b"\x01") == QUIETEST_DBFS  # no whole sample


def test_meter_counts_packets_and_silence():
    meter = MicMeter()
    meter.start(10.0)
    assert meter.silent_s(13.0) == 3.0 and meter.level is None
    for i, amplitude in enumerate((100, 30000, 100)):
        meter.add(tone(amplitude), 13.0 + i * 0.16)
    assert meter.packets == 3 and meter.loudest > -5 and meter.level < -40
    assert meter.packets_per_s(13.32) == pytest.approx(6.25)
    assert meter.silent_s(14.32) == pytest.approx(1.0)


# ----- the listen page -----

@pytest.fixture
def page():
    with ListenPage("127.0.0.1", 0) as page:  # port 0: any free port
        yield page


def test_page_and_unknown_paths(page):
    with urllib.request.urlopen(page.url, timeout=2) as answer:
        assert b"Listen" in answer.read()
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(page.url + "other", timeout=2)


def test_audio_reaches_the_browser_unchanged(page):
    with urllib.request.urlopen(page.url + "audio", timeout=2) as audio:
        assert page.listening == 1  # the headers are sent after the listener is added
        page.send(tone(1000))
        page.send(tone(2000))
        assert audio.read(2 * 5120) == tone(1000) + tone(2000)


def test_a_slow_listener_never_blocks_the_command(page):
    listener = page._add_listener()
    for _ in range(LISTENER_QUEUE + 5):
        page.send(b"xx")
    assert listener.qsize() == LISTENER_QUEUE


def test_sending_with_no_listeners(page):
    page.send(b"xx")


# ----- telemetry microphone -----

@pytest.fixture
def microphone(monkeypatch):
    """A fake stream: put packets in the returned list."""
    packets = []

    def fake_receive(sock, timeout):
        return packets.pop(0) if packets else None

    monkeypatch.setattr(multicast, "interface_ip", lambda interface: "127.0.0.1")
    monkeypatch.setattr(multicast, "join_multicast", lambda *args: contextlib.nullcontext())
    monkeypatch.setattr(multicast, "receive", fake_receive)
    monkeypatch.setenv("COLUMNS", "200")
    return packets


def test_microphone_with_sound(microphone, capsys):
    microphone += [tone(1000)] * 3
    assert cli(["telemetry", "microphone", "-t", "0.3", "--port", "0"]) == 0
    captured = capsys.readouterr()
    assert "http://127.0.0.1:" in captured.err and "3 packets" in captured.err
    assert "dBFS" in captured.out


def test_microphone_that_is_off(microphone, capsys):
    assert cli(["telemetry", "microphone", "-t", "0.2", "--port", "0"]) == 1
    assert "L1 + L2" in capsys.readouterr().err


def test_microphone_port_taken(microphone, page, capsys):
    port = page.url.rstrip("/").rpartition(":")[2]
    assert cli(["telemetry", "microphone", "-t", "0.2", "--port", port]) == 1
    assert "--port" in capsys.readouterr().err


def test_microphone_without_the_robots_network(capsys):
    assert cli(["--iface", "nosuch0", "telemetry", "microphone", "-t", "0.2"]) == 1
    assert "nosuch0 has no IPv4 address" in capsys.readouterr().err


# ----- telemetry cameras -----

def camera(**changes):
    return {"label": "left eye", "ok": True, "fps": 30.0, "requested_fps": 30, "width": 640, "height": 496,
            "frozen": False, **changes}


@pytest.fixture
def relay(monkeypatch):
    """A fake camera relay: set relay["cameras"], or relay["error"] to an exception. Notes every request."""
    relay = {"cameras": {"head/0": camera()}, "error": None, "asked": []}

    def fetch(method, url, timeout):
        relay["asked"].append(f"{method} {url}")
        if relay["error"]:
            raise relay["error"]
        return {"cameras": relay["cameras"]}

    monkeypatch.setattr(camera_poller.CameraRound.__init__, "__defaults__", (fetch, False))
    monkeypatch.setattr(telemetry_sensors, "CAMERA_CHECK_PAUSE_S", 0.01)
    monkeypatch.setenv("COLUMNS", "200")
    return relay


def test_cameras_all_fine(relay, capsys):
    assert cli(["telemetry", "cameras", "-t", "0.05", "--relay", "http://x:1"]) == 0
    captured = capsys.readouterr()
    assert "http://x:1/" in captured.err
    assert "left eye" in captured.out and "30.0 / 30" in captured.out and "640x496" in captured.out
    assert len(relay["asked"]) > 1 and set(relay["asked"]) == {"POST http://x:1/check"}  # fresh numbers each time


@pytest.mark.parametrize("bad, text", [
    ({"ok": False, "error": "sensor gone"}, "sensor gone"),
    ({"frozen": True}, "frozen"),
])
def test_one_bad_camera(relay, capsys, bad, text):
    relay["cameras"]["head/1"] = camera(**bad)
    assert cli(["telemetry", "cameras", "-t", "0.01"]) == 1
    assert text in capsys.readouterr().out


def test_cameras_without_a_relay(relay, capsys):
    relay["error"] = ConnectionRefusedError(111, "Connection refused")
    assert cli(["telemetry", "cameras", "-t", "0.01"]) == 1
    captured = capsys.readouterr()
    assert "connection refused" in captured.out and "--relay" in captured.err


def test_cameras_with_nothing_checked(relay):
    relay["cameras"] = {}
    assert cli(["telemetry", "cameras", "-t", "0.01"]) == 1


def test_stopping_during_the_first_camera_check_says_so(relay, capsys):
    relay["error"] = KeyboardInterrupt()
    assert cli(["telemetry", "cameras"]) == 1
    assert "Stopped" in capsys.readouterr().err
