"""The camera check, bridge side: the camera poller, the snapshot's cameras, and the cameras rule.

The relay itself (bridge/camera_relay/relay.py) is a separate program; these tests use a fake one.
"""

import pytest

from fakes import START, FakeSource
from h2_bridge.checkup import limits
from h2_bridge.checkup.engine import Checkup
from h2_bridge.checkup.models import Status
from h2_bridge.telemetry.core_topics import CORE_TOPICS
from h2_bridge.telemetry.constants import CAMERA_TOPIC
from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.poll_loop import run
from h2_bridge.telemetry.snapshot import SnapshotBuilder
from h2_bridge.telemetry.sources.pollers.cameras import CameraPoller
from h2_bridge.telemetry.sources.live_source import LiveSource


def camera(name="head/0", label="left eye", ok=True, fps=30.0, requested=30, frozen=False, error=None,
           watched=False, checked_at=START):
    return {"name": name, "label": label, "requested_fps": requested, "ok": ok, "fps": fps, "width": 640,
            "height": 496, "frozen": frozen, "jpeg_kb": 24.3, "error": error, "watched": watched,
            "from": "live" if watched else "check", "checked_at": checked_at}


def relay_answer(**faults):
    """The relay's /check or /health answer: four healthy cameras, with `faults` replacing some."""
    cams = {
        "head/0": camera(),
        "head/1": camera("head/1", "right eye"),
        "wrist/0": camera("wrist/0", "left wrist", fps=15.0, requested=15),
        "wrist/1": camera("wrist/1", "right wrist", fps=15.0, requested=15),
    }
    cams.update(faults)
    return {"fake": True, "check_s": 2.0, "cameras": cams}


# ---------------------------------------------------------------- The poller


class FakeRelay:
    """fetch(method, url, timeout) with scripted answers: a dict, or an exception to raise."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def __call__(self, method, url, timeout):
        self.asked.append((method, url))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _rounds(relay, n):
    got = []
    poller = CameraPoller("http://relay:8090/", lambda t, topic, data: got.append((topic, data)),
                          clock=lambda: 1.0, fetch=relay)
    for _ in range(n):
        poller.ask_once()
    return got


def test_the_poller_checks_once_then_only_reads_the_health():
    relay = FakeRelay(relay_answer())
    got = _rounds(relay, 3)
    assert relay.asked == [("POST", "http://relay:8090/check"), ("GET", "http://relay:8090/health"),
                           ("GET", "http://relay:8090/health")]
    assert all(topic == CAMERA_TOPIC and data["reachable"] for topic, data in got)
    assert got[0][1]["cameras"]["head/0"]["fps"] == 30.0


def test_an_unreachable_relay_is_still_a_message_and_the_check_is_asked_again():
    relay = FakeRelay(ConnectionRefusedError(111, "Connection refused"), relay_answer())
    got = _rounds(relay, 3)
    assert got[0][1] == {"reachable": False, "error": "connection refused", "cameras": {}}
    assert [m for m, _ in relay.asked] == ["POST", "POST", "GET"]  # checked again until answered


def test_a_bad_answer_counts_as_unreachable():
    got = _rounds(FakeRelay({"cameras": "nope"}), 1)
    assert got[0][1]["reachable"] is False


def test_stop_ends_the_thread():
    poller = CameraPoller("http://relay:8090", lambda *a: None, every_s=0.01, fetch=FakeRelay(relay_answer())).start()
    poller.stop()
    assert not poller._thread.is_alive()


def test_camera_messages_share_the_live_sources_inbox():
    source = LiveSource("test0", 0, CORE_TOPICS, fsm=False, relay=None)  # never started: no DDS
    source._put(1.0, CAMERA_TOPIC, {"reachable": False, "error": "timed out", "cameras": {}})
    assert source.poll() == [Message(1.0, CAMERA_TOPIC, {"reachable": False, "error": "timed out", "cameras": {}})]


# ---------------------------------------------------------------- The snapshot


def _snapshot(*messages, seconds=1.0):
    source = FakeSource(duration=seconds, extra=list(messages))
    builder = SnapshotBuilder(source.topics, source.dropped)
    run(source, [builder], poll_secs=0)
    return builder.snapshot(source.now())


def test_the_snapshot_has_no_cameras_without_camera_messages():
    assert _snapshot().cameras is None


def test_the_snapshot_names_the_cameras_and_their_age():
    answer = relay_answer(**{"wrist/1": None})  # never checked yet: left out
    snap = _snapshot(Message(START + 0.5, CAMERA_TOPIC, {"reachable": True, "error": None, "cameras": answer["cameras"]}),
                     seconds=2.0)
    assert [c.label for c in snap.cameras.cameras] == ["left eye", "right eye", "left wrist"]
    assert snap.cameras.cameras[0].fps == 30.0 and snap.cameras.cameras[0].age_s == pytest.approx(2.0)
    assert snap.cameras.age_s == pytest.approx(1.5)


def test_a_bad_camera_message_lands_in_bad():
    snap = _snapshot(Message(START + 0.1, CAMERA_TOPIC, {"reachable": True, "cameras": {"head/0": {"ok": True}}}))
    assert snap.cameras is None and CAMERA_TOPIC in snap.bad


# ---------------------------------------------------------------- The rule, end to end


def check_with(answers, seconds=10.0):
    """Checkup on a healthy fake robot plus camera messages: [(t after start, data)]. Returns the cameras result."""
    extra = [Message(START + t, CAMERA_TOPIC, data) for t, data in answers]
    source = FakeSource(duration=seconds, extra=extra)
    builder = SnapshotBuilder(source.topics, source.dropped)
    checkup = Checkup(builder)
    run(source, [builder, checkup], poll_secs=0)
    result = {r.name: r for r in checkup.results()}["cameras"]
    return checkup, result


def every_5_s(data, seconds=10.0):
    return [(t, data) for t in range(0, int(seconds), 5)]


def ok(**faults):
    return {"reachable": True, "error": None, "cameras": relay_answer(**faults)["cameras"]}


def test_healthy_cameras_pass():
    checkup, result = check_with(every_5_s(ok()))
    assert result.status == Status.PASS and result.checked == 5  # four cameras + the relay
    assert checkup.findings() == []


def test_no_relay_address_is_no_data():
    _, result = check_with([])
    assert result.status == Status.NO_DATA


def test_a_camera_with_no_picture_fails():
    checkup, result = check_with(every_5_s(ok(**{"wrist/1": camera("wrist/1", "right wrist", ok=False, fps=0.0,
                                                                   requested=15, error="no picture: Device busy")})))
    assert result.status == Status.FAIL
    (finding,) = checkup.findings()
    assert finding.subject == "right wrist" and "Device busy" in finding.message


def test_a_frozen_camera_fails():
    checkup, result = check_with(every_5_s(ok(**{"head/1": camera("head/1", "right eye", frozen=True)})))
    assert [(f.subject, f.status) for f in checkup.findings()] == [("right eye", Status.FAIL)]


def test_a_slow_camera_warns():
    checkup, _ = check_with(every_5_s(ok(**{"head/0": camera(fps=12.0)})))
    (finding,) = checkup.findings()
    assert finding.status == Status.WARN and finding.value == 12.0 and finding.limit == limits.CAMERA_FPS_OK * 30


def test_an_unreachable_relay_warns_on_the_relay_not_the_cameras():
    checkup, _ = check_with(every_5_s({"reachable": False, "error": "connection refused", "cameras": {}}))
    (finding,) = checkup.findings()
    assert (finding.subject, finding.status) == ("camera relay", Status.WARN)
    assert "connection refused" in finding.message


def test_a_relay_that_comes_back_clears_its_warning():
    answers = [(0, {"reachable": False, "error": "connection refused", "cameras": {}}), (5, ok())]
    checkup, result = check_with(answers)
    assert checkup.findings() == [] and result.status == Status.WARN  # it did warn earlier in the run


def test_a_poller_that_stops_answering_warns():
    checkup, _ = check_with([(0, ok())], seconds=limits.CAMERA_RESULT_STALE_S + 5)
    assert [(f.subject, f.status) for f in checkup.findings()] == [("camera relay", Status.WARN)]
