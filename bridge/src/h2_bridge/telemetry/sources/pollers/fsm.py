"""FsmPoller: asks the robot for its FSM state about once a second.

    poller = FsmPoller(queries, put).start()     # queries: a RobotQueries, made after init_dds()
    ...                                          # put(t, FSM_TOPIC, data) after each round
    poller.stop()

Every round sends one message, whether the robot answered or not:

    {"fsm_id": 4,    "name": "FixStand", "code": 0}      # answered
    {"fsm_id": None, "name": None,       "code": 3104}   # no answer (codes: robot_queries.ERROR_NAMES)

So "the robot didn't answer" (code isn't 0) looks different from "the poller stopped" (no new messages).

The names come from the robot too. They're asked for first, then every NAMES_RETRY_S until it answers.
Both questions only read; they change nothing on the robot.
"""

import time

from h2_bridge.robot_queries import fsm_names
from h2_bridge.telemetry.constants import FSM_TOPIC
from h2_bridge.telemetry.sources.pollers.periodic import PeriodicPoller

FSM_POLL_S = 1.0
NAMES_RETRY_S = 10.0  # until the robot lists its FSM names


class FsmRound:
    """One round: ask for the FSM names if they're still missing, then for the FSM state.

    Parameters
    ----------
    queries : RobotQueries
        Asks the robot (or a fake with the same ask(), in tests).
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
    """A PeriodicPoller running an FsmRound: put(t, FSM_TOPIC, data) once per `every_s`."""
    return PeriodicPoller(FsmRound(queries), put, every_s, clock, name="fsm-poller")
