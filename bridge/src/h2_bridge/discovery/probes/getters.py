"""The getters probe: which of Unitree's query-only getters answer on this robot, and how fast.

    run(settings) -> GetterScan
    load(data)    -> GetterScan

Asks every getter in robot_queries.QUERIES once, through RobotQueries (the allowlist: only calls
checked in the SDK to read, never a client handed out). They include what the bridge's pollers ask
(fsm_id and available_fsms for the FSM poller, volume for the command service), so a getter added to
QUERIES shows up here by itself.

Each answer: answered, or why not (3102 service not running, e.g. every loco getter in development
mode; 3104 no answer in time), how long it took, and the answer in a few words.
Making the clients takes ~0.5 s each; a getter whose service isn't running waits the whole timeout.
"""

import json
from dataclasses import dataclass

from h2_bridge.discovery.models import Probe
from h2_bridge.robot.fsm import MOTION_CLIP_IDS
from h2_bridge.robot_queries import QUERIES, SERVICE_NAMES, fsm_names, volume_of


# ----- Result -----
@dataclass(frozen=True)
class GetterAnswer:
    """One allowlisted getter, asked once: did its service answer, how fast, and what."""

    name: str  # the query's name in robot_queries.QUERIES, "fsm_id"
    service: str  # the service it asks, as the services list names it: "/api/sport" (LocoClient's)
    method: str  # the SDK call, "GetFsmId"
    about: str  # what it tells
    code: int  # 0: answered; else the RPC error (3102: service not running, 3104: no answer in time)
    error: str  # the error in words; "" when answered
    seconds: float  # how long the call took
    value: object  # the answer as the SDK gave it (JSON-safe); None unless answered
    summary: str  # the answer in a few words: "4 (FixStand)", "31 FSMs", "60"


@dataclass(frozen=True)
class GetterScan:
    """What the getters probe found."""

    timeout_s: float  # each getter waited at most this long
    answers: tuple = ()  # of GetterAnswer, in QUERIES' order


TIMEOUT_S = 1.0  # per getter, like `modes`
SUMMARY_CHARS = 40  # a longer answer is cut in the summary (the whole one is saved)


def _json_safe(value):
    """The value as plain JSON data (tuples become lists); anything JSON can't hold becomes its text."""
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return str(value)


def _summary(answer, names):
    """An answer in a few words; `names` is {fsm id: name} from available_fsms, if it answered."""
    if not answer.ok:
        return ""
    if answer.name == "available_fsms":  # the main states, and the motion clips (ids MOTION_CLIP_IDS+) counted
        ids = fsm_names(answer)
        clips = sum(i >= MOTION_CLIP_IDS for i in ids)
        return f"{len(ids) - clips} states + {clips} motion clips" if clips else f"{len(ids)} states"
    if answer.name == "fsm_id" and answer.value in names:
        return f"{answer.value} ({names[answer.value]})"
    if answer.name == "volume" and volume_of(answer) is not None:
        return str(volume_of(answer))
    text = answer.value if isinstance(answer.value, str) else json.dumps(_json_safe(answer.value))
    return text if len(text) <= SUMMARY_CHARS else text[:SUMMARY_CHARS - 3] + "..."


def _service_of(name):
    """The service a getter asks, as the services list names it: "fsm_id" -> "/api/sport"."""
    return f"/api/{SERVICE_NAMES[QUERIES[name][0]]}"


def describe(answers):
    """A GetterScan from RobotQueries' Answers (pure: the answers only)."""
    by_name = {a.name: a for a in answers}
    names = fsm_names(by_name["available_fsms"]) if "available_fsms" in by_name else {}
    rows = []
    for a in answers:
        _, method, about = QUERIES[a.name]
        rows.append(GetterAnswer(a.name, _service_of(a.name), method, about, a.code, a.error, round(a.seconds, 3),
                                 _json_safe(a.value) if a.ok else None, _summary(a, names)))
    return GetterScan(TIMEOUT_S, tuple(rows))


def prepare(settings):
    """Main thread: start DDS and import the SDK's clients (not safe from two threads at once).
    Making them (~0.5 s each) and asking stay in run(), in the probe's thread."""
    from h2_bridge.dds_setup import init_dds
    from h2_bridge.robot_queries import import_clients

    init_dds(settings.interface, settings.domain_id)
    import_clients()


def run(settings, queries=None):
    """Start DDS (once per process) and ask every getter once. `queries`: a RobotQueries, for tests."""
    if queries is None:
        from h2_bridge.dds_setup import init_dds
        from h2_bridge.robot_queries import RobotQueries

        init_dds(settings.interface, settings.domain_id)
        queries = RobotQueries(timeout_s=TIMEOUT_S)
    return describe(queries.ask_all())


def load(data):
    """A GetterScan from its saved dict. The service is worked out again from the getter's name: scans saved
    before 2026-12-11 (evening) say "/api/loco" for what is Unitree's "sport" service."""
    answers = (GetterAnswer(**{**a, "service": _service_of(a["name"])} if a["name"] in QUERIES else a)
               for a in data["answers"])
    return GetterScan(data["timeout_s"], tuple(answers))


PROBE = Probe("getters", run, load, prepare)
