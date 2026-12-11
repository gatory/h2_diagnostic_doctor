"""FsmPoller: asks the robot for its FSM state about once a second, in its own thread.

FsmRound is what one round asks; FsmPoller runs it in a PeriodicPoller (periodic_poller.py).

    poller = FsmPoller(RobotQueries(timeout_s=FSM_TIMEOUT_S), put=source_inbox_put).start()
    ...                                   # put(t, FSM_TOPIC, data) about once a second
    poller.stop()

Each attempt hands out one message on FSM_TOPIC (telemetry/core_topics.py), answered or not:

    {"fsm_id": 4,    "name": "FixStand", "code": 0}      # answered
    {"fsm_id": None, "name": None,       "code": 3104}   # no answer (robot_queries.ERROR_NAMES)

so the snapshot can tell "the robot didn't answer" (code != 0) from "the poller stopped"
(no new message: its age grows). The names come from one `available_fsms` query, asked
first and again every NAMES_RETRY_S until the robot answers it.

Only the live source runs one (it owns DDS; robot_queries.py needs init_dds() first).
Query-only: `fsm_id` and `available_fsms` are getters on the
allowlist in CLAUDE.md, asked at ~1 Hz, never per poll.
"""

import time

from h2_bridge.robot_queries import fsm_names
from h2_bridge.telemetry.core_topics import FSM_TOPIC
from h2_bridge.telemetry.sources.periodic_poller import PeriodicPoller

FSM_POLL_S = 1.0  # one fsm_id query a second
FSM_TIMEOUT_S = 0.5  # shorter than FSM_POLL_S: an unanswered query never delays the next one
NAMES_RETRY_S = 10.0  # until the FSM list is answered, ask for it again this often
# An FSM answer older than this means the poller has stopped (3 missed rounds): show the state as
# unknown. The dashboard uses the same 3 s (dashboard/src/ui/home/FSMStateBlock.tsx).
FSM_STALE_S = 3 * FSM_POLL_S


class FsmRound:
    """One FSM round: the FSM names if still missing (and due), then the FSM id.

    Parameters
    ----------
    queries : RobotQueries
        The query-only client (or a fake with the same ask()).
    """

    topic = FSM_TOPIC

    def __init__(self, queries):
        self._queries = queries
        self._names = {}  # fsm id -> the robot's name for it; {} until available_fsms is answered
        self._names_asked = None  # time.monotonic() of the last available_fsms query

    def ask(self):
        now = time.monotonic()
        if not self._names and (self._names_asked is None or now - self._names_asked >= NAMES_RETRY_S):
            self._names_asked = now
            self._names = fsm_names(self._queries.ask("available_fsms"))
        answer = self._queries.ask("fsm_id")
        fsm_id = answer.value if answer.ok else None
        return {"fsm_id": fsm_id, "name": self._names.get(fsm_id), "code": answer.code}


def FsmPoller(queries, put, every_s=FSM_POLL_S, clock=time.time):  # noqa: N802 (named like the class it returns)
    """A PeriodicPoller running an FsmRound: put(t, FSM_TOPIC, data) once per `every_s`.

    A function, not a class: the thread is PeriodicPoller's, the questions are FsmRound's.
    """
    return PeriodicPoller(FsmRound(queries), put, every_s, clock, name="fsm-poller")
