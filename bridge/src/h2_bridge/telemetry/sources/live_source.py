"""LiveSource: messages from the robot over DDS. Read-only: it subscribes, and asks (query-only).

    DDS thread    our handler stamps the arrival time and drops a Message.from_sdk(...) in the
                  inbox; it becomes a dict only when someone reads .data (models.Message)
    FSM thread    the FsmPoller (fsm_poller.py) asks the robot's FSM state about once a second
                  and drops each answer in the same inbox, on FSM_TOPIC (core_topics.py)
    camera thread with a relay address: the CameraPoller (camera_poller.py) asks the camera relay
                  how the cameras are, every 5 s, on CAMERA_TOPIC (no video, small JSON)
    main thread   poll() empties the inbox: every Message, oldest first

The handler must stay tiny, or DDS overwrites messages before we take them.
The inbox is capped; overflow drops the oldest and counts it in `dropped`.
"""

import threading
import time
from collections import deque

from h2_bridge.telemetry.models import Message
from h2_bridge.telemetry.sources.base_source import Source, TopicError

# Inbox cap (~30 s of core topics) so a stalled poll() can't use unbounded memory
MAX_PENDING = 10_000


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

    Attributes
    ----------
    dropped : dict[str, int]
        Messages lost per topic because poll() fell behind (inbox over MAX_PENDING). Should stay 0.
    fsm_error : str | None
        Why the FSM poller couldn't start (the rest still runs: the snapshot's FSM then stays None).
    """

    live = True

    def __init__(self, interface, domain_id, topics, fsm=True, relay=None):
        super().__init__(topics)
        self.interface = interface
        self.domain_id = domain_id
        self.dropped = dict.fromkeys(self.topics, 0)
        self.fsm_error = None
        self._fsm = fsm
        self._inbox = deque()  # Messages, oldest first
        self._lock = threading.Lock()  # the DDS and FSM threads and poll() all touch the inbox
        self._subscribers = []
        self._fsm_poller = None
        self._relay = relay
        self._camera_poller = None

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
        if self._fsm:
            self._start_fsm_poller()
        if self._relay:
            from h2_bridge.telemetry.sources.camera_poller import CameraPoller

            self._camera_poller = CameraPoller(self._relay, self._put).start()
        return self

    def _start_fsm_poller(self):
        """Start the FSM poller. If its clients can't be made, note why and carry on without it."""
        from h2_bridge.robot_queries import RobotQueries
        from h2_bridge.telemetry.sources.fsm_poller import FSM_TIMEOUT_S, FsmPoller

        try:
            queries = RobotQueries(timeout_s=FSM_TIMEOUT_S, services=("loco",))  # after init_dds(): it uses the SDK's DDS setup
        except Exception as e:  # the telemetry matters more than the FSM: don't fail the whole source
            self.fsm_error = f"can't ask the FSM state: {e}"
            return
        self._fsm_poller = FsmPoller(queries, self._put).start()

    def _make_handler(self, topic):
        """Callback for one topic (the SDK passes only the message, not its topic)."""

        def handle(msg):  # DDS thread: keep it tiny (no conversion here)
            self._queue(Message.from_sdk(time.time(), topic, msg))

        return handle

    def _put(self, t, topic, data):
        """For the FSM and camera pollers (their own threads): one message that's already plain data."""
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
        pollers = (self._fsm_poller, self._camera_poller)
        self._fsm_poller = self._camera_poller = None
        for poller in pollers:
            if poller is not None:
                poller.stop()
        subscribers, self._subscribers = self._subscribers, []
        for sub in subscribers:
            sub.Close()
