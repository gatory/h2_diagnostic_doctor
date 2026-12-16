"""LiveSource: messages from the robot over DDS. Read-only: it subscribes, and asks (query-only).

    DDS thread      our handler stamps the arrival time and drops a Message.from_sdk(...) in the
                    inbox; it becomes a dict only when someone reads .data (models.Message)
    poller threads  one PeriodicPoller (pollers/periodic.py) per plan in live_pollers() (pollers/live_poller.py), each
                    dropping its answers in the same inbox as plain data:
                      fsm      FsmPoller (pollers/fsm.py): the FSM state about once a second, on FSM_TOPIC
                      cameras  with a relay address, CameraPoller (pollers/cameras.py): how the cameras
                               are, every 5 s, on CAMERA_TOPIC (no video, small JSON)
                      microphone  if asked for, MicPoller (pollers/microphone.py): how loud it is, twice a
                               second, on MIC_TOPIC (never the sound)
    main thread     poll() empties the inbox: every Message, oldest first

The handler must stay tiny, or DDS overwrites messages before we take them.
The inbox is capped; overflow drops the oldest and counts it in `dropped`.
"""

import threading
import time
from collections import deque

from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.constants import MAX_PENDING
from h2_bridge.telemetry.sources.base_source import Source, TopicError
from h2_bridge.telemetry.sources.pollers.live_poller import live_pollers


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
        Also ask the robot's FSM state about once a second (FsmPoller), as messages on FSM_TOPIC.
        FSM_TOPIC isn't in `topics`: it's not a DDS topic, so the topic rules never judge it.
    relay : str | None
        The camera relay's address (e.g. "http://127.0.0.1:8090"): also ask it how the cameras are
        (CameraPoller), as messages on CAMERA_TOPIC. None: no camera messages.
    microphone : bool
        Also say how loud the microphone is (MicPoller), as messages on MIC_TOPIC. Never the sound.

    Attributes
    ----------
    dropped : dict[str, int]
        Messages lost per topic because poll() fell behind (inbox over MAX_PENDING). Should stay 0.
    poller_errors : dict[str, str]
        Why a poller couldn't start, by plan name (the rest still runs: that snapshot part stays None).
    """

    live = True

    def __init__(self, interface, domain_id, topics, fsm=True, relay=None, microphone=False):
        super().__init__(topics)
        self.interface = interface
        self.domain_id = domain_id
        self.dropped = dict.fromkeys(self.topics, 0)
        self.poller_errors = {}
        self._plans = live_pollers(fsm, relay, interface if microphone else None)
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
        for plan in self._plans:
            self._start_poller(plan)
        return self

    def _start_poller(self, plan):
        """Make and start one poller. If it can't be made, note why and carry on without it."""
        try:
            poller = plan.make(self._put)
        except Exception as e:  # the telemetry matters more than any one poller: don't fail the whole source
            self.poller_errors[plan.name] = f"{plan.failed}: {e}"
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
        """Empty the inbox and hand out every Message, oldest first (DDS ones convert on first .data)."""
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
