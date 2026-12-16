"""The FSM state: the FSM poller's data (FSM_TOPIC, telemetry/sources/pollers/fsm.py) -> Fsm."""

from dataclasses import dataclass

from h2_bridge.robot import fsm


@dataclass(frozen=True)
class Fsm:
    """The robot's FSM state: the live source's FSM poller's newest answer (FSM_TOPIC)."""

    fsm_id: int | None  # None if the robot didn't answer
    name: str | None  # the robot's own name for it ("FixStand"); None if unanswered or not known yet
    gear: str | None  # robot/fsm.py gear id ("ready"); None for any other state (Sit, a mimic clip...)
    answered: bool  # the query got an answer (code 0)
    code: int  # 0, or the RPC error (robot_queries.ERROR_NAMES; 3102 = no service listening, 3104 = no answer)
    age_s: float  # since that answer, on the source's clock: grows if the poller stops


def read_fsm(data, age_s):
    """An FSM_TOPIC message's data (sources/pollers/fsm.py) -> Fsm."""
    fsm_id, code = data["fsm_id"], data["code"]
    if not isinstance(code, int) or (fsm_id is not None and not isinstance(fsm_id, int)):
        raise TypeError(f"fsm_id/code aren't ints: {fsm_id!r}, {code!r}")
    answered = code == 0 and fsm_id is not None
    gear = fsm.gear_of(fsm_id) if answered else None
    name = data["name"]
    if name is None and gear is not None:  # the FSM list wasn't answered yet: the five gears' names are known
        name = fsm.GEARS[gear][1]
    return Fsm(fsm_id if answered else None, name if answered else None, gear, answered, code, age_s)
