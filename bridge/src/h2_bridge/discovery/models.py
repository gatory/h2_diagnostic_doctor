"""Data model for one discovery run: what every part of discovery shares.

    Scan, ScanSettings, Probe              one run, its settings, and what a probe is (scan.py, probes/)
    Snapshot (Participant, Endpoint)       the DDS probe's raw result: plain facts about the DDS network
    Interfaces (Topic, Service, Action)    a Snapshot sorted by kind (interfaces.py)

Each other probe's result dataclasses are at the top of its own module (probes/cameras.py
CameraScan, probes/microphones.py MicScan, probes/getters.py GetterScan): only that probe makes them.
Keeping the raw facts means a scan recorded on the robot can be re-analyzed later on any machine.
"""

from dataclasses import dataclass, field
from typing import Callable, Literal

EndpointKind = Literal["writer", "reader"]


@dataclass
class Participant:
    """One DDS participant: one connection a program opened to the DDS network.

    Usually one per program, but a program can open several participants.
    Its properties say which program (process name, PID) and which
    computer (hostname, IP) it belongs to.
    """

    key: str
    # Extra identifying info some programs attach to their QoS (may be empty).
    properties: dict[str, str] = field(default_factory=dict)


@dataclass
class Endpoint:
    """One writer or reader on a topic."""

    key: str
    participant_key: str  # endpoint owner ID
    kind: EndpointKind
    topic_name: str
    type_name: str  # msg type
    qos: dict = field(default_factory=dict) # QoS policies as a dict, for inspection
    has_type_info: bool = False # True if it announced a type ID (its type definition may be fetchable)


@dataclass
class Snapshot:
    """Everything seen during one discovery run, plus how it was taken."""

    taken_at: str  # ISO 8601 timestamp of when the run started
    host: str  # machine the run happened on
    interface: str  # network interface it listened on, e.g. "eth10"
    domain_id: int  # DDS domain ID it listened on
    duration_s: float
    participants: list[Participant] = field(default_factory=list)
    endpoints: list[Endpoint] = field(default_factory=list)


# ----- Snapshot Interfaces -----

@dataclass(frozen=True)
class Topic:
    """One topic, with who writes and reads it."""

    name: str  # short name, "/lf/lowstate"
    dds_name: str  # "rt/lf/lowstate"
    types: tuple  # short type names; more than one means writers disagree (see robot_findings.md)
    writers: tuple = field(default=(), repr=False)  # discovery Endpoints
    readers: tuple = field(default=(), repr=False)


@dataclass(frozen=True)
class Service:
    """One service: a standard one (rq/ + rr/ topics) or a Unitree RPC one (rt/api/<name>/request + /response).

    servers: participants reading its requests (0: nobody answers, e.g. loco in development mode).
    clients: participants writing requests to it.
    """

    name: str  # "/bms_ctr_node/get_parameters", "/api/loco"
    kind: str  # "standard" | "unitree" (interfaces.STANDARD / UNITREE)
    type: str | None  # "rcl_interfaces/srv/GetParameters"; None for Unitree (one generic Request_, api_id inside)
    servers: int
    clients: int
    dds_topics: tuple  # (request topic, reply topic) as named in DDS


@dataclass(frozen=True)
class Action:
    """One action, found by its /_action/ topics."""

    name: str  # "/fibonacci"
    type: str | None  # "example_interfaces/action/Fibonacci"; None if its send_goal service wasn't seen
    servers: int  # participants reading its send_goal requests
    clients: int  # participants writing them
    dds_topics: tuple  # every DDS topic that belongs to it, sorted


@dataclass(frozen=True)
class Interfaces:
    """Everything a discovery Snapshot holds, sorted by kind of interface (interfaces.list_interfaces)."""

    topics: tuple  # of Topic, by name
    services: tuple  # of Service, by name (both kinds in one list)
    actions: tuple  # of Action, by name
    other: tuple  # DDS topic names with no short name (not rt/, rq/ or rr/), sorted


# ----- One run of every probe (scan.py, probes/) -----

@dataclass(frozen=True)
class ScanSettings:
    """What a scan was asked to do; every probe gets the same settings and uses what it needs."""

    interface: str  # network interface to the robot, e.g. "eth10"
    domain_id: int  # DDS domain
    duration_s: float  # how long the DDS probe listens
    relay_url: str | None  # the camera relay's address; None: don't ask it


@dataclass(frozen=True)
class Probe:
    """One kind of input to look for. No base class: a name and two or three functions.

    run(settings) -> result: looks (read-only) and returns a dataclass; raises only when it can't look at all
                             (the scan notes why and the other probes go on). Runs in its own thread.
    load(data) -> result:    the result back from its saved dict (dataclasses.asdict of it).
    prepare(settings):       optional, on the main thread before any probe starts: imports and set-up that
                             aren't safe side by side (two threads importing CycloneDDS at once fail on a
                             half-loaded module), e.g. starting DDS. Raising skips this probe, noted.
    """

    name: str  # "dds", "getters", "cameras", "microphones": also its section in a saved scan
    run: Callable
    load: Callable
    prepare: Callable | None = None


@dataclass
class Scan:
    """One discovery run: each probe's result, or why it couldn't run."""

    taken_at: str  # ISO 8601, when the run started
    host: str  # machine the run happened on
    interface: str
    domain_id: int
    duration_s: float  # the DDS probe's listening time
    results: dict = field(default_factory=dict)  # probe name -> its result
    errors: dict = field(default_factory=dict)  # probe name -> why it couldn't run

    @property
    def dds(self):
        """The DDS probe's Snapshot, or None if this scan didn't run it."""
        return self.results.get("dds")
