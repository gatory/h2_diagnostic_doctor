"""The FSM state: the poller (fake robot), the live source's inbox, the Snapshot's Fsm, recordings, the server message."""

import json
import threading

import pytest

from fakes import START, FakeSource
from h2_bridge.cli import telemetry_tables
from h2_bridge.parts_reader.fsm import read_fsm
from h2_bridge.robot_queries import Answer
from h2_bridge.telemetry import poll_loop
from h2_bridge.telemetry.core_topics import CORE_TOPICS
from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.recording_format import RecordingReader, RecordingWriter
from h2_bridge.telemetry.constants import FSM_TOPIC
from h2_bridge.telemetry.snapshot import SnapshotBuilder
from h2_bridge.telemetry.sources import live_source
from h2_bridge.telemetry.sources.pollers import fsm as fsm_poller, live_pollers
from h2_bridge.telemetry.sources.pollers.fsm import FsmPoller
from h2_bridge.telemetry.sources.live_source import LiveSource
from h2_bridge.telemetry.sources.replay_source import ReplaySource
from h2_bridge.utils import output_paths

NAMES = ([0, 1, 3, 4, 601], ["Invalid", "Passive", "Sit", "FixStand", "HybridWalk"])


class FakeQueries:
    """RobotQueries' ask(), from a script: {query name: [Answer value or error code, ...]}; the last one repeats."""

    def __init__(self, script):
        self.script = {name: list(values) for name, values in script.items()}
        self.asked = []

    def ask(self, name):
        self.asked.append(name)
        values = self.script[name]
        value = values.pop(0) if len(values) > 1 else values[0]
        if isinstance(value, int) and value >= 3000:  # an RPC error code
            return Answer(name, value, None, 0.0)
        return Answer(name, 0, value, 0.0)


def _poll(queries, rounds):
    """Run a poller fast until it has handed out `rounds` messages; return them as (t, topic, data)."""
    got, enough = [], threading.Event()

    def put(t, topic, data):
        got.append((t, topic, data))
        if len(got) >= rounds:
            enough.set()

    poller = FsmPoller(queries, put, every_s=0.001).start()
    assert enough.wait(2.0), "the poller didn't hand out enough messages"
    poller.stop()
    return got[:rounds]


# ---------------------------------------------------------------- The poller


def test_the_poller_hands_out_each_answer_with_its_name():
    got = _poll(FakeQueries({"available_fsms": [NAMES], "fsm_id": [4, 601]}), rounds=2)
    assert [topic for _, topic, _ in got] == [FSM_TOPIC, FSM_TOPIC]
    assert [data for _, _, data in got] == [
        {"fsm_id": 4, "name": "FixStand", "code": 0},
        {"fsm_id": 601, "name": "HybridWalk", "code": 0},
    ]


def test_an_unanswered_query_is_still_a_message():
    got = _poll(FakeQueries({"available_fsms": [NAMES], "fsm_id": [3104]}), rounds=1)
    assert got[0][2] == {"fsm_id": None, "name": None, "code": 3104}


def test_the_fsm_list_is_asked_once_then_only_until_answered(monkeypatch):
    answered = FakeQueries({"available_fsms": [NAMES], "fsm_id": [4]})
    _poll(answered, rounds=5)
    assert answered.asked.count("available_fsms") == 1

    monkeypatch.setattr(fsm_poller, "NAMES_RETRY_S", 0.0)  # retry on every round, to see it happen
    late = FakeQueries({"available_fsms": [3104, 3104, NAMES], "fsm_id": [4]})
    got = _poll(late, rounds=5)
    assert [data["name"] for _, _, data in got] == [None, None, "FixStand", "FixStand", "FixStand"]
    assert late.asked.count("available_fsms") == 3


def test_stop_ends_the_thread():
    poller = FsmPoller(FakeQueries({"available_fsms": [NAMES], "fsm_id": [4]}), lambda *a: None, every_s=0.01).start()
    poller.stop()
    assert not poller._thread.is_alive()
    poller.stop()  # twice is fine


# ---------------------------------------------------------------- The live source's inbox (no DDS needed)


def test_fsm_messages_share_the_live_sources_inbox(monkeypatch):
    source = LiveSource("test0", 0, CORE_TOPICS, fsm=False)  # never started: no DDS
    source._put(1.0, FSM_TOPIC, {"fsm_id": 4, "name": "FixStand", "code": 0})
    assert source.poll() == [Message(1.0, FSM_TOPIC, {"fsm_id": 4, "name": "FixStand", "code": 0})]
    assert source.poll() == []

    monkeypatch.setattr(live_source, "MAX_PENDING", 2)
    for t in (1.0, 2.0, 3.0):
        source._put(t, FSM_TOPIC, {})
    assert [m.t for m in source.poll()] == [2.0, 3.0]
    assert source.dropped[FSM_TOPIC] == 1  # counted, without a KeyError (FSM_TOPIC isn't in CORE_TOPICS)


# ---------------------------------------------------------------- The Snapshot's Fsm


@pytest.mark.parametrize("data, fsm_id, name, gear, answered", [
    ({"fsm_id": 4, "name": "FixStand", "code": 0}, 4, "FixStand", "ready", True),
    ({"fsm_id": 3, "name": "Sit", "code": 0}, 3, "Sit", None, True),  # a real state, not one of the gears
    ({"fsm_id": 601, "name": None, "code": 0}, 601, "HybridWalk", "walk1", True),  # names not answered yet
    ({"fsm_id": 999, "name": None, "code": 0}, 999, None, None, True),  # unknown and unnamed
    ({"fsm_id": None, "name": None, "code": 3104}, None, None, None, False),  # no answer
    ({"fsm_id": None, "name": None, "code": 3102}, None, None, None, False),  # no walking controller (development mode)
])
def test_read_fsm(data, fsm_id, name, gear, answered):
    fsm = read_fsm(data, 0.4)
    assert (fsm.fsm_id, fsm.name, fsm.gear, fsm.answered, fsm.age_s) == (fsm_id, name, gear, answered, 0.4)
    assert fsm.code == data["code"]


@pytest.mark.parametrize("code, text", [(3104, "no answer"), (3102, "no loco service")])
def test_the_watch_view_tells_no_service_from_no_answer(code, text):
    from h2_bridge.cli.telemetry_tables import _fsm_text

    assert text in _fsm_text(read_fsm({"fsm_id": None, "name": None, "code": code}, 0.4))


def _builder_with(*fsm_messages):
    builder = SnapshotBuilder(CORE_TOPICS)
    builder.add(list(fsm_messages), START)
    return builder


def test_the_snapshot_has_no_fsm_before_its_first_message():
    builder = SnapshotBuilder(CORE_TOPICS)
    builder.add([], START)
    assert builder.snapshot(START).fsm is None


def test_the_snapshot_keeps_the_newest_answer_and_its_age():
    builder = _builder_with(Message(START - 2, FSM_TOPIC, {"fsm_id": 1, "name": "Passive", "code": 0}),
                            Message(START - 1, FSM_TOPIC, {"fsm_id": 4, "name": "FixStand", "code": 0}))
    fsm = builder.snapshot(START).fsm
    assert fsm.gear == "ready" and fsm.age_s == pytest.approx(1.0)
    assert builder.snapshot(START + 5).fsm.age_s == pytest.approx(6.0)  # the poller went quiet: age grows
    assert FSM_TOPIC not in builder.snapshot(START).topics  # not a topic: the topic rules never judge it


def test_a_bad_fsm_message_lands_in_bad():
    snap = _builder_with(Message(START, FSM_TOPIC, {"fsm_id": "four", "code": 0})).snapshot(START)
    assert snap.fsm is None and FSM_TOPIC in snap.bad


# ---------------------------------------------------------------- Recording and replay keep it


class _LiveLike:
    interface, domain_id, topics = "test0", 0, CORE_TOPICS
    dropped = dict.fromkeys(CORE_TOPICS, 0)


def test_a_recording_keeps_the_fsm_and_a_replay_brings_it_back(tmp_path, monkeypatch):
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)

    def with_fsm(messages, t):  # the live source's mix: DDS topics plus one FSM answer
        return messages + [Message(t, FSM_TOPIC, {"fsm_id": 601, "name": "HybridWalk", "code": 0})]

    source = FakeSource(duration=2.0)
    with RecordingWriter(_LiveLike(), "fsm") as writer:
        while not source.done:
            writer.add(with_fsm(source.poll(), source.now()), source.now())

    with RecordingReader(writer.path) as reader:  # the header still lists only the DDS topics
        assert set(reader.topics) == set(CORE_TOPICS)
    replay = ReplaySource(writer.path, step_s=0.25)
    builder = SnapshotBuilder(replay.topics, replay.dropped)
    poll_loop.run(replay, [builder], poll_secs=0)
    replay.close()
    fsm = builder.snapshot(replay.now()).fsm
    assert fsm is not None and fsm.gear == "walk1" and fsm.name == "HybridWalk"


# ---------------------------------------------------------------- The server message


def test_the_server_message_carries_the_fsm():
    from h2_bridge.checkup.engine import Checkup
    from h2_bridge.server.messages import snapshot_message

    builder = _builder_with(Message(START, FSM_TOPIC, {"fsm_id": 4, "name": "FixStand", "code": 0}))
    checkup = Checkup(builder)
    checkup.add([], START)
    msg = snapshot_message(builder.snapshot(START), checkup, live=True)
    assert msg["snapshot"]["fsm"] == {"fsm_id": 4, "name": "FixStand", "gear": "ready", "answered": True,
                                      "code": 0, "age_s": 0.0}
    json.dumps(msg, allow_nan=False)


def test_poller_timing_constants_make_sense():
    # A query that times out must still leave time before the next round, or rounds would bunch up.
    assert live_pollers.FSM_TIMEOUT_S < fsm_poller.FSM_POLL_S < telemetry_tables.FSM_STALE_S
