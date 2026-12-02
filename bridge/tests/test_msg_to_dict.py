"""msg_to_dict: SDK-style dataclasses -> plain JSON-safe data, with its two speed shortcuts."""

import json
import math
from dataclasses import dataclass, field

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
