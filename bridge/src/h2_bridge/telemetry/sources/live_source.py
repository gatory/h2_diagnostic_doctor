"""LiveSource: messages from the robot, over DDS. It only reads, and never changes anything on the robot.

Messages come in on several threads and wait in one inbox until poll() takes them:

    DDS thread      adds each message from the subscribed topics, with its arrival time
    poller threads  one per extra input (pollers/): the FSM state, the cameras, the microphone's level
    main thread     poll() empties the inbox, oldest message first

The DDS callback only stamps and stores: if it were slow, DDS would overwrite messages before we take
them. The inbox holds at most MAX_PENDING messages; past that, the oldest is dropped and counted.
"""

import threading
import time
from collections import deque

from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.sources.base_source import Source, TopicError
from h2_bridge.telemetry.sources.pollers.live_pollers import live_pollers

MAX_PENDING = 10_000  # most messages waiting, ~30 s


class LiveSource(Source):
    """Subscribes to `topics` on the robot over DDS and hands out every message via poll().

    Parameters
    ----------
    interface : str
        Network interface DDS uses, e.g. "eth10".
    domain_id : int
        DDS domain; must match the robot's.
    topics : dict[str, TopicSpec]
        Topics to subscribe to, e.g. CORE_TOPICS.
    fsm : bool
        Also ask the robot's FSM state, as messages on FSM_TOPIC. It isn't in `topics`, because
        it isn't a DDS topic.
    relay : str | None
        The camera relay's address, e.g. "http://127.0.0.1:8090": also ask it how the cameras are,
        as messages on CAMERA_TOPIC. None: don't.
    microphone : bool
        Also measure how loud the microphone is, as messages on MIC_TOPIC. Never the sound.

    Attributes
    ----------
    dropped : dict[str, int]
        Messages lost per topic because poll() fell behind. Should stay 0.
    poller_errors : dict[str, str]
        Why a poller couldn't start, by its name. The rest still runs; that part of the snapshot stays None.
    """

    live = True

    def __init__(self, interface, domain_id, topics, fsm=True, relay=None, microphone=False):
        super().__init__(topics)
        self.interface = interface
        self.domain_id = domain_id
        self.dropped = dict.fromkeys(self.topics, 0)
        self.poller_errors = {}
        self._poller_specs = live_pollers(fsm, relay, interface if microphone else None)
        self._inbox = deque()  # Messages, oldest first
        self._lock = threading.Lock()  # the DDS thread, the poller threads and poll() all touch the inbox
        self._subscribers = []
        self._pollers = []  # started ones, to stop in close()

    def start(self):
        """Start DDS and subscribe to every topic. Raises DDSError or TopicError; nothing is left subscribed on failure."""
        from unitree_sdk2py.core.channel import ChannelSubscriber

        from h2_bridge.dds_setup import init_dds

        if self._subscribers:
            return self

        init_dds(self.interface, self.domain_id)
        try:
            for name, spec in self.topics.items():
                try:
                    sub = ChannelSubscriber(name, spec.msg_type)
                    sub.Init(self._make_handler(name))
                except Exception as e:
                    raise TopicError(f"can't subscribe to {name!r} ({spec.type_name}): {e}") from e
                self._subscribers.append(sub)
        except Exception:
            self.close()
            raise
        for spec in self._poller_specs:
            self._start_poller(spec)
        return self

    def _start_poller(self, spec):
        """Make and start one poller. If it can't be made, note why and carry on without it."""
        try:
            poller = spec.make(self._put)
        except Exception as e:  # the telemetry matters more than any one poller: don't fail the whole source
            self.poller_errors[spec.name] = f"{spec.failed}: {e}"
            return
        self._pollers.append(poller.start())

    def _make_handler(self, topic):
        """Callback for one topic (the SDK passes only the message, not its topic)."""

        def handle(msg):  # DDS thread: keep it tiny (no conversion here)
            self._queue(Message.from_sdk(time.time(), topic, msg))

        return handle

    def _put(self, t, topic, data):
        """For the pollers (their own threads): one message that's already plain data."""
        self._queue(Message(t, topic, data))

    def _queue(self, message):
        with self._lock:
            if len(self._inbox) >= MAX_PENDING:
                lost = self._inbox.popleft().topic
                self.dropped[lost] = self.dropped.get(lost, 0) + 1  # FSM_TOPIC too, though not in `topics`
            self._inbox.append(message)

    def poll(self):
        """Empty the inbox: every Message since the last call, oldest first."""
        with self._lock:  # swap in an empty inbox; hold the lock briefly
            inbox, self._inbox = self._inbox, deque()
        return list(inbox)

    def now(self):
        """Wall-clock time, the same clock the handler stamps arrivals with."""
        return time.time()

    def close(self):
        """Stop the pollers and unsubscribe from every topic. Safe to call twice."""
        pollers, self._pollers = self._pollers, []
        for poller in pollers:
            poller.stop()
        subscribers, self._subscribers = self._subscribers, []
        for sub in subscribers:
            sub.Close()
