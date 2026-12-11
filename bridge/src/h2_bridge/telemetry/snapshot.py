"""Snapshot: the robot's state at one moment, as plain named values.

    builder = SnapshotBuilder(source.topics, source.dropped)
    run(source, [builder, ...])            # a poll-loop consumer: keeps the newest message per topic
    snap = builder.snapshot(source.now())
    snap.body.joints[18].name              # "L_elbow"
    snap.battery.cell_spread               # 14 (mV)
    snap.topics["rt/lf/lowstate"].hz       # 20.1
    snap.fsm.gear                          # "ready" (the FSM poller's newest answer)
    snap.remote.buttons                    # ("L1",) while L1 is held (from LowState_.wireless_remote)
    snap.cameras.cameras[0].fps            # 30.0 (the camera relay's newest numbers, live with --relay)

A Snapshot turns raw messages (motor_state[18]["temperature"][0]) into named
values once, with the parts' readers (h2_bridge.parts), so the dashboard,
checkup and the server never repeat that mapping. It is the newest
message per topic, not history, and it holds facts, not verdicts: "spread
14 mV", never "battery OK" (that's checkup's job).

A part whose topic hasn't sent anything yet is None. A topic whose newest
message has an unexpected shape is listed in `bad` and its part is None too,
so one odd message can never crash a consumer.

Not to be confused with discovery.models.Snapshot (one discovery run).
"""

from dataclasses import dataclass

# The parts and their readers live in h2_bridge.parts; imported here so `from telemetry.snapshot import Body`
# and friends keep working (the noqa: re-exported on purpose).
from h2_bridge.parts.body import Body, Joint, read_body  # noqa: F401
from h2_bridge.parts.cameras import CameraHealth, Cameras, read_cameras  # noqa: F401
from h2_bridge.parts.fsm import Fsm, read_fsm  # noqa: F401
from h2_bridge.parts.hands import Hand, HandMotor, read_hand  # noqa: F401
from h2_bridge.parts.imu import Imu, read_imu  # noqa: F401
from h2_bridge.parts.power import Battery, Board, read_battery, read_board  # noqa: F401
from h2_bridge.parts.remote import read_remote
from h2_bridge.robot.remote import Remote
from h2_bridge.telemetry.core_topics import CAMERA_TOPIC, FSM_TOPIC
from h2_bridge.telemetry.rate_meter import RateMeter, latest

# Core topic names, as in telemetry/core_topics.py.
LOWSTATE = "rt/lf/lowstate"
TORSO_IMU = "rt/lf/secondary_imu"
BATTERY = "rt/lf/bmsstate"
MAIN_BOARD = "rt/lf/mainboardstate"
HANDS = {"left": "rt/dex5/left/state", "right": "rt/dex5/right/state"}

# What reading a message of the wrong shape raises (a missing key, a short list, a None).
_SHAPE_ERRORS = (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError)


# ---------------------------------------------------------------- What the snapshot adds to the parts


@dataclass(frozen=True)
class TopicStatus:
    """How one topic is arriving: what checkup's topic rules and the Topics panel read."""

    name: str
    expected_hz: float | None  # None: no expectation (not a core topic)
    hz: float  # over the rate meter's window (2 s); 0.0 if silent
    avg_hz: float | None  # over the whole run; None below 2 messages
    count: int  # messages so far
    age_s: float | None  # since the newest message; None before the first
    dropped: int | None  # lost by the live source; None for a replay (can't drop)


@dataclass(frozen=True)
class Snapshot:
    t: float  # the source's clock when it was taken
    topics: dict  # name -> TopicStatus, in the source's order
    body: Body | None
    torso_imu: Imu | None
    hands: dict  # "left"/"right" -> Hand | None
    battery: Battery | None
    board: Board | None
    fsm: Fsm | None  # None before the first FSM message (always None from a recording made without it)
    remote: Remote | None  # the hand-held controller, from rt/lf/lowstate; None before its first message
    cameras: Cameras | None  # the camera relay's numbers (live with a relay address); None before / without
    bad: frozenset  # topics whose newest message has an unexpected shape

    @property
    def any_data(self):
        """True once at least one message has arrived."""
        return any(status.count for status in self.topics.values())


# ---------------------------------------------------------------- Building one


class SnapshotBuilder:
    """Poll-loop consumer: keeps the newest message per topic and every topic's rates.

    Attributes
    ----------
    meter : RateMeter
        Fed with every message; its `total` is the message count per topic.
    newest : dict[str, Message]
        The newest message per topic so far.
    """

    def __init__(self, topics, dropped=None):
        """topics: {name: TopicSpec} the source delivers; dropped: the source's `dropped` (None for a replay)."""
        self.topics = dict(topics)
        self.dropped = dropped  # the live source's own dict, so it stays current
        self.meter = RateMeter()
        self.newest = {}
        self._cached = None  # (now, Snapshot): consumers in one poll share one build

    def add(self, messages, now):
        self.meter.add(messages)  # every message, so rates are true
        self.newest.update(latest(messages))  # only the newest, for the snapshot
        self._cached = None

    def snapshot(self, now):
        """The Snapshot at `now` (the source's clock)."""
        if self._cached and self._cached[0] == now:
            return self._cached[1]
        data = {topic: message.data for topic, message in self.newest.items()}
        bad = set()

        def part(topic, read, *args):
            """read(data, *args) for `topic`'s newest message; None if none yet or a bad shape."""
            if topic not in data:
                return None
            try:
                return read(data[topic], *args)
            except _SHAPE_ERRORS:
                bad.add(topic)
                return None

        snap = Snapshot(
            t=now,
            topics={name: self._topic_status(name, spec, now) for name, spec in self.topics.items()},
            body=part(LOWSTATE, read_body),
            torso_imu=part(TORSO_IMU, read_imu),
            hands={side: part(topic, read_hand, side) for side, topic in HANDS.items()},
            battery=part(BATTERY, read_battery),
            board=part(MAIN_BOARD, read_board),
            fsm=part(FSM_TOPIC, read_fsm, self._age(FSM_TOPIC, now)),
            remote=part(LOWSTATE, read_remote),
            cameras=part(CAMERA_TOPIC, read_cameras, now, self._age(CAMERA_TOPIC, now)),
            bad=frozenset(bad),
        )
        self._cached = (now, snap)
        return snap

    def _age(self, topic, now):
        message = self.newest.get(topic)
        return None if message is None else now - message.t

    def _topic_status(self, name, spec, now):
        message = self.newest.get(name)
        return TopicStatus(
            name=name,
            expected_hz=spec.expected_hz,
            hz=self.meter.hz(name, now),
            avg_hz=self.meter.average_hz(name),
            count=self.meter.total.get(name, 0),
            age_s=None if message is None else now - message.t,
            dropped=None if self.dropped is None else self.dropped.get(name, 0),
        )
