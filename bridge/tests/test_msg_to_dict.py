"""msg_to_dict (SDK-style dataclasses -> plain JSON-safe data, two speed shortcuts) and Message's lazy .data."""

import json
import math
from dataclasses import dataclass, field

from h2_bridge.telemetry import models
from h2_bridge.telemetry.models import Message
from h2_bridge.utils.msg_to_dict import msg_to_dict


@dataclass
class Motor:
    q: float = 0.0
    temperature: list = field(default_factory=lambda: [0, 0])  # ints: the copy-as-is shortcut


@dataclass
class State:
    tick: int = 0
    rpy: list = field(default_factory=lambda: [0.0, 0.0, 0.0])  # floats: the one-step shortcut
    motors: list = field(default_factory=lambda: [Motor(), Motor()])  # dataclasses: item by item
    remote: bytes = b"\x55\x51"
    pair: tuple = (1, 2.5)
    name: str = "h2"


def test_nested_message_becomes_plain_data():
    assert msg_to_dict(State(tick=7)) == {
        "tick": 7,
        "rpy": [0.0, 0.0, 0.0],
        "motors": [{"q": 0.0, "temperature": [0, 0]}, {"q": 0.0, "temperature": [0, 0]}],
        "remote": [0x55, 0x51],
        "pair": [1, 2.5],
        "name": "h2",
    }


def test_nan_and_inf_become_none_everywhere():
    msg = State(rpy=[1.0, math.nan, -math.inf], motors=[Motor(q=math.inf)], pair=(math.nan, 3))
    out = msg_to_dict(msg)
    assert out["rpy"] == [1.0, None, None]  # inside a list of plain numbers
    assert out["motors"][0]["q"] is None  # a single field
    assert out["pair"] == [None, 3]
    json.dumps(out, allow_nan=False)  # strict JSON: would raise on a NaN left behind


def test_lists_are_new_lists_not_the_messages_own():
    msg = State()
    out = msg_to_dict(msg)
    out["rpy"].append(9.0)
    assert msg.rpy == [0.0, 0.0, 0.0]  # changing the result never changes the message


def test_mixed_and_empty_lists():
    assert msg_to_dict([1, 2.0, True, "x", None]) == [1, 2.0, True, "x", None]
    assert msg_to_dict([]) == []
    assert msg_to_dict([[1.0, math.nan], [2]]) == [[1.0, None], [2]]


def test_the_same_class_converts_the_same_way_twice():
    # The second call uses the field names kept from the first.
    assert msg_to_dict(Motor(q=1.5)) == {"q": 1.5, "temperature": [0, 0]}
    assert msg_to_dict(Motor(q=2.5)) == {"q": 2.5, "temperature": [0, 0]}


# ---------------------------------------------------------------- Message: lazy conversion


def _count_conversions(monkeypatch):
    """Replace models.msg_to_dict with a counting copy; returns the counter list."""
    calls = []

    def counting(obj):
        calls.append(obj)
        return msg_to_dict(obj)

    monkeypatch.setattr(models, "msg_to_dict", counting)
    return calls


def test_an_sdk_message_is_converted_only_when_read_and_only_once(monkeypatch):
    calls = _count_conversions(monkeypatch)
    msg = Message.from_sdk(1.0, "rt/x", Motor(q=math.nan))
    assert calls == [] and "not converted yet" in repr(msg)
    assert msg.data == {"q": None, "temperature": [0, 0]}
    assert msg.data is msg.data  # the same dict every time: kept, not rebuilt
    assert len(calls) == 1


def test_plain_and_sdk_messages_compare_by_their_data():
    assert Message.from_sdk(1.0, "rt/x", Motor(q=2.0)) == Message(1.0, "rt/x", {"q": 2.0, "temperature": [0, 0]})
    assert Message(1.0, "rt/x", {}) != Message(2.0, "rt/x", {})


def test_the_snapshot_builder_converts_only_the_newest_message_per_topic(monkeypatch):
    from fakes import START

    from h2_bridge.telemetry.core_topics import CORE_TOPICS
    from h2_bridge.telemetry.snapshot import SnapshotBuilder

    calls = _count_conversions(monkeypatch)
    builder = SnapshotBuilder(CORE_TOPICS)
    batch = [Message.from_sdk(START + i / 100, "rt/lf/bmsstate", Motor(q=float(i))) for i in range(25)]
    builder.add(batch, START + 0.25)
    builder.snapshot(START + 0.25)  # reads .data of the newest only (the shape is wrong for a battery: fine)
    builder.snapshot(START + 0.25)  # cached snapshot
    builder.add([], START + 0.5)
    builder.snapshot(START + 0.5)  # same newest message again: already converted
    assert len(calls) == 1 and calls[0].q == 24.0
