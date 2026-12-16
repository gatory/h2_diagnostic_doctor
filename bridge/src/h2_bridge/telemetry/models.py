"""Data model for telemetry: which topics we read, and the messages they carry.

    TopicSpec   one topic we know how to read (name, SDK class, expected rate)
    Message     one message received from a topic, as plain data

A Message is the same whether it came from the robot or a recording, so
everything downstream (watch, the recorder, the dashboard server) works
on either.

From the robot, a Message is lazy: it keeps the SDK object and converts it to
plain data (msg_to_dict) only the first time something reads `.data`, then keeps
the result. Most messages are never read (the snapshot only uses the newest per
topic), so most are never converted: ~280 messages/s in, a few dozen converted.
A recorder reads every one, so recording still converts all of them.
"""

from dataclasses import dataclass

from h2_bridge.utils.msg_to_dict import msg_to_dict


@dataclass(frozen=True)
class TopicSpec:
    """One topic the bridge subscribes to. Frozen: this is fixed config, not state."""

    name: str  # e.g. "rt/lf/lowstate"
    msg_type: type  # SDK message class that decodes it, e.g. LowState_
    expected_hz: float | None  # rate measured on the Thor; None if not measured yet

    @property
    def type_name(self):
        """DDS type name as discovery reports it, e.g. "unitree_hg::msg::dds_::LowState_"."""
        return self.msg_type.__idl_typename__.replace(".", "::")


class Message:
    """One message from one topic.

        Message(t, topic, {"soc": 80})           # already plain data (a recording, tests)
        Message.from_sdk(t, topic, sdk_message)  # from DDS: converted on first .data

    Attributes
    ----------
    t : float
        Arrival time, seconds since the epoch (time.time()).
    topic : str
        e.g. "rt/lf/lowstate".
    data : dict
        The message as plain, JSON-safe Python data (read-only property; see from_sdk).

    Read `.data` on the thread that polls (the main thread), never in the DDS callback.
    """

    __slots__ = ("t", "topic", "_data", "_sdk")  # ~280 a second: no per-object __dict__

    def __init__(self, t, topic, data):
        self.t = t
        self.topic = topic
        self._data = data
        self._sdk = None

    @classmethod
    def from_sdk(cls, t, topic, sdk_message):
        """A Message whose data is converted from `sdk_message` the first time it's read."""
        message = cls(t, topic, None)
        message._sdk = sdk_message
        return message

    @property
    def data(self):
        if self._sdk is not None:  # first read: convert once, then drop the SDK object
            self._data = msg_to_dict(self._sdk)
            self._sdk = None
        return self._data

    def __eq__(self, other):
        if not isinstance(other, Message):
            return NotImplemented
        return (self.t, self.topic, self.data) == (other.t, other.topic, other.data)

    __hash__ = None  # __eq__ compares the data, which is a dict: not hashable

    def __repr__(self):
        data = "<not converted yet>" if self._sdk is not None else repr(self._data)
        return f"Message(t={self.t!r}, topic={self.topic!r}, data={data})"
