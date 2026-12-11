"""Data model for one discovery run.

A Snapshot holds plain facts about what was seen on the DDS network.
Interfaces (with Topic, Service, Action) is what it holds sorted by kind, built by interfaces.py.
Keeping the raw facts means a snapshot recorded on the robot can be
re-analyzed later on any machine.
"""

from dataclasses import dataclass, field
from typing import Literal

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
