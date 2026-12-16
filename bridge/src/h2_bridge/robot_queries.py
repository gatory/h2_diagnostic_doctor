"""Query-only service calls: ask Unitree's services what the robot is doing, change nothing.

    init_dds("eth10", 0)
    queries = RobotQueries()
    queries.ask("fsm_id")        # Answer(name="fsm_id", code=0, value=4, seconds=0.012)
    queries.ask_all()            # every query in QUERIES, in order
    fsm_names(queries.ask("available_fsms"))   # {1: "Passive", 4: "FixStand", ...}

The SDK's MotionSwitcherClient, LocoClient and AudioClient carry both getters and
commands (SelectMode, ReleaseMode, SetFsmId, Move, SetVolume...). This module creates
them for asking and never hands them out (robot_commands.py makes its own AudioClient
for the few allowed setters): the only calls reachable
through it are the getters in QUERIES, each checked in the SDK to only read.
Add one only after reading its SDK code.

A call sends one request on rt/api/<service>/request and waits for the answer
on .../response (up to `timeout_s`). Ask about once a second at most, never per poll.
Needs init_dds() first (it uses the SDK's DDS setup).
"""

import time
from dataclasses import dataclass

# name -> (service, SDK method, what it tells). All checked in unitree_sdk2py to be getters.
# GetPhase only reads too, but the SDK marks it deprecated, so it isn't asked.
QUERIES = {
    "motion_mode": ("motion_switcher", "CheckMode", "which controller has the robot (Unitree's mode name)"),
    "fsm_id": ("loco", "GetFsmId", "the locomotion state machine's current state id"),
    "fsm_mode": ("loco", "GetFsmMode", "the state machine's mode"),
    "available_fsms": ("loco", "GetAvailableFsmIds", "every FSM id with its name"),
    "balance_mode": ("loco", "GetBalanceMode", "balance mode"),
    "stand_height": ("loco", "GetStandHeight", "stand height"),
    "swing_height": ("loco", "GetSwingHeight", "foot swing height"),
    "arm_sdk": ("loco", "GetArmSdkStatus", "whether arm_sdk control is enabled"),
    "volume": ("voice", "GetVolume", "the speaker's volume (0-100)"),
}

# Every service QUERIES uses. RobotQueries makes a client for each one it's given (all by default).
SERVICES = ("motion_switcher", "loco", "voice")

# Each one's name on the network (rt/api/<name>/request), from the SDK's *_SERVICE_NAME constants.
# Not always ours: the H2 LocoClient talks to Unitree's "sport" service.
SERVICE_NAMES = {"motion_switcher": "motion_switcher", "loco": "sport", "voice": "voice"}

# The SDK's RPC error codes (unitree_sdk2py/rpc/internal.py), for messages.
ERROR_NAMES = {
    3001: "unknown error",
    3102: "service not running (nothing listening)",  # NO_SERVICE below
    3103: "API not registered",
    3104: "no answer (timeout)",
    3105: "answer to another API",
    3106: "bad answer data",
    3107: "invalid lease",
    3201: "service couldn't send",
    3202: "service internal error",
    3203: "service doesn't implement this API",
    3204: "bad parameter",
    3205: "lease denied",
    3206: "lease doesn't exist",
    3207: "lease already exists",
}

# 3102 (the SDK's "couldn't send the request") in practice: the SDK waited the whole timeout and
# found no service listening on rt/api/<service>/request, so it never sent. For "loco", that's Unitree's walking controller
# ("sport") not running, e.g. in development mode. 3104 instead: it's listening but didn't answer.
NO_SERVICE = 3102

BAD_ANSWER = 3106  # an answer came, but it couldn't be read


@dataclass(frozen=True)
class Answer:
    """One query's answer. `value` is None unless code is 0."""

    name: str
    code: int  # 0: answered; otherwise an RPC error (ERROR_NAMES)
    value: object  # whatever the SDK returned: an int, a dict, ([ids], [names]) for available_fsms
    seconds: float  # how long the call took

    @property
    def ok(self):
        return self.code == 0

    @property
    def error(self):
        """The error in words; "" when it answered."""
        return "" if self.ok else ERROR_NAMES.get(self.code, f"error {self.code}")


class RobotQueries:
    """The getters in QUERIES, and nothing else. Create it after init_dds()."""

    def __init__(self, timeout_s=1.0, clients=None, services=SERVICES):
        """clients: {service: client}, for tests; by default the SDK's own clients, one per name in
        `services` (each one's Init() takes ~0.5 s, so ask only for the ones you use)."""
        if clients is None:
            clients = {name: _make_client(name) for name in services}
            for client in clients.values():
                client.SetTimeout(timeout_s)
                client.Init()
        self.__clients = clients  # name-mangled: not meant to be reached from outside

    def ask(self, name):
        """Run query `name` (a key of QUERIES; anything else raises KeyError, also one whose
        service this RobotQueries wasn't made with) and return its Answer."""
        service, method, _ = QUERIES[name]
        start = time.monotonic()
        try:
            result = getattr(self.__clients[service], method)()
        except Exception:  # the SDK raises on bad JSON in an answer
            return Answer(name, BAD_ANSWER, None, time.monotonic() - start)
        seconds = time.monotonic() - start
        code, rest = result[0], result[1:]
        if code != 0:
            return Answer(name, code, None, seconds)
        return Answer(name, code, rest[0] if len(rest) == 1 else tuple(rest), seconds)

    def ask_all(self):
        """Every query in QUERIES whose service this RobotQueries has, in order."""
        return [self.ask(name) for name, (service, _, _) in QUERIES.items() if service in self.__clients]


def _client_class(service):
    """The SDK's client class for `service` (a name in SERVICES); importing it is the slow, not-thread-safe part."""
    if service == "motion_switcher":
        from unitree_sdk2py.comm.motion_switcher.motion_switcher_client import MotionSwitcherClient

        return MotionSwitcherClient
    if service == "loco":
        from unitree_sdk2py.h2.loco.h2_loco_client import LocoClient

        return LocoClient
    if service == "voice":  # Unitree documents the G1 AudioClient as the H2's (docs/voice.md)
        from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient

        return AudioClient
    raise KeyError(service)


def _make_client(service):
    """A new SDK client for `service` (a name in SERVICES)."""
    return _client_class(service)()


def import_clients(services=SERVICES):
    """Import the SDK client modules now, on this thread, without making any client: for code that
    makes them in another thread while other threads import CycloneDDS too (discovery's probes)."""
    for service in services:
        _client_class(service)


def volume_of(answer):
    """The volume (0-100) from a `volume` Answer, or None. The SDK hands back the parsed JSON:
    {"volume": 60} (a bare number is accepted too)."""
    value = answer.value if answer.ok else None
    if isinstance(value, dict):
        value = value.get("volume")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def fsm_names(answer):
    """{fsm id: name} from an `available_fsms` Answer ((ids, names)); {} if it wasn't answered."""
    if not answer.ok or not isinstance(answer.value, tuple) or len(answer.value) != 2:
        return {}
    ids, names = answer.value
    return dict(zip(ids, names))
