"""The `telemetry watch` screen: the microphone and camera panels, and the options that fill them."""

import io

import pytest
from fakes import START, FakeSource
from rich.console import Console

from h2_bridge.checkup.engine import Checkup
from h2_bridge.cli.telemetry_tables import dashboard
from h2_bridge.telemetry.constants import CAMERA_TOPIC, MIC_TOPIC
from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.poll_loop import run
from h2_bridge.telemetry.snapshot import SnapshotBuilder

SOUND = {"listening": True, "packets": 3, "level": -35.2, "error": None}
CAMERA = {"label": "left eye", "ok": True, "fps": 30.0, "requested_fps": 30, "width": 640, "height": 496,
          "frozen": False, "jpeg_kb": 40.0, "watched": False, "error": None, "checked_at": START + 1.0}


def screen(*extra, width=190):
    """The whole screen as text, with these (topic, data) messages besides the robot's own."""
    source = FakeSource(duration=3.0, extra=[Message(START + 1.0, topic, data) for topic, data in extra])
    builder = SnapshotBuilder(source.topics, dict.fromkeys(source.topics, 0))  # live: with the Drop column
    checkup = Checkup(builder)
    run(source, [builder, checkup], poll_secs=0)
    text = io.StringIO()
    Console(file=text, width=width).print(dashboard(builder.snapshot(source.now()), checkup))
    return text.getvalue()


def cameras(**changes):
    return CAMERA_TOPIC, {"reachable": True, "error": None, "cameras": {"head/0": {**CAMERA, **changes}}}


@pytest.mark.parametrize("data, text", [
    (SOUND, "-35 dBFS"),
    ({**SOUND, "packets": 0, "level": None}, "no sound data"),
    ({"listening": False, "packets": 0, "level": None, "error": "no network"}, "no network"),
    ({"level": "loud"}, "unexpected message shape"),
])
def test_microphone_panel(data, text):
    assert text in screen((MIC_TOPIC, data))


@pytest.mark.parametrize("message, text", [
    (cameras(), "30.0 / 30"),
    (cameras(), "2s │"),
    (cameras(watched=True), "live"),
    (cameras(frozen=True), "frozen"),
    (cameras(ok=False, fps=None), "no picture"),
    ((CAMERA_TOPIC, {"reachable": False, "error": "connection refused", "cameras": {}}), "connection refused"),
    ((CAMERA_TOPIC, {}), "unexpected message shape"),
])
def test_cameras_panel(message, text):
    assert text in screen(message)


def test_a_narrow_terminal_only_cuts_the_cameras():
    text = screen(cameras(), (MIC_TOPIC, SOUND), width=160)
    assert "100.0 / 100" in text and "-35 dBFS" in text and "3870-3872 mV" in text


def test_without_them_the_panels_say_so():
    assert screen().count("no data") == 2


def options_given(monkeypatch, *flags):
    """What `telemetry watch` asks the live source for."""
    from h2_bridge.cli.root_parser import cli
    from h2_bridge.telemetry.sources import live_source

    asked = {}

    def source(*args, **options):
        asked.update(options)
        return FakeSource(duration=0.5)

    monkeypatch.setattr(live_source, "LiveSource", source)
    cli(["telemetry", "watch", "-q", *flags])
    return asked


def test_watch_asks_for_both_by_default(monkeypatch):
    assert options_given(monkeypatch) == {"microphone": True, "relay": "http://127.0.0.1:8090"}


def test_watch_can_leave_them_out(monkeypatch):
    assert options_given(monkeypatch, "--no-microphone", "--no-cameras") == {"microphone": False, "relay": None}
