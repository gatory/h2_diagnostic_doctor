"""PeriodicPoller (the thread) and the rounds it runs, each on its own.

The FSM and camera pollers' end-to-end tests stay in test_fsm.py and test_cameras.py.
"""

import threading

from test_cameras import FakeRelay, relay_answer
from test_fsm import NAMES, FakeQueries
from h2_bridge.telemetry.core_topics import CAMERA_TOPIC, FSM_TOPIC
from h2_bridge.telemetry.sources.camera_poller import CameraRound
from h2_bridge.telemetry.sources.fsm_poller import FsmRound
from h2_bridge.telemetry.sources.periodic_poller import PeriodicPoller


class CountingRound:
    """A round that returns 1, 2, 3, ... on a made-up topic."""

    topic = "test/count"

    def __init__(self):
        self.n = 0

    def ask(self):
        self.n += 1
        return {"n": self.n}


# ---------------------------------------------------------------- The poller, with a fake round


def test_ask_once_stamps_the_rounds_data_with_the_clock_and_its_topic():
    got = []
    poller = PeriodicPoller(CountingRound(), lambda *m: got.append(m), every_s=1.0, clock=lambda: 7.5)
    poller.ask_once()
    poller.ask_once()
    assert got == [(7.5, "test/count", {"n": 1}), (7.5, "test/count", {"n": 2})]
    assert not poller._thread.is_alive()  # ask_once needs no thread


def test_the_thread_runs_rounds_until_stopped():
    enough = threading.Event()
    got = []

    def put(*message):
        got.append(message)
        if len(got) >= 3:
            enough.set()

    poller = PeriodicPoller(CountingRound(), put, every_s=0.001, name="test-poller").start()
    assert enough.wait(2.0)
    poller.stop()
    assert not poller._thread.is_alive()
    assert poller._thread.name == "test-poller"
    assert [data["n"] for _, _, data in got[:3]] == [1, 2, 3]


# ---------------------------------------------------------------- The rounds, without a poller


def test_fsm_round_returns_the_data_and_keeps_the_names():
    queries = FakeQueries({"available_fsms": [NAMES], "fsm_id": [4, 3104]})
    fsm = FsmRound(queries)
    assert fsm.topic == FSM_TOPIC
    assert fsm.ask() == {"fsm_id": 4, "name": "FixStand", "code": 0}
    assert fsm.ask() == {"fsm_id": None, "name": None, "code": 3104}
    assert queries.asked.count("available_fsms") == 1


def test_camera_round_checks_until_answered_then_reads_the_health():
    relay = FakeRelay(TimeoutError(), relay_answer())
    cameras = CameraRound("http://relay:8090/", fetch=relay)
    assert cameras.topic == CAMERA_TOPIC
    assert cameras.ask() == {"reachable": False, "error": "timed out", "cameras": {}}
    assert cameras.ask()["reachable"] is True
    assert cameras.ask()["reachable"] is True
    assert relay.asked == [("POST", "http://relay:8090/check"), ("POST", "http://relay:8090/check"),
                           ("GET", "http://relay:8090/health")]
