"""The words checkup uses.

    Status        pass, warn, fail or no data
    Observation   what a rule sees on one subject (a topic, a joint, a hand...) right now
    Rule          one check: takes a Snapshot, returns Observations
    Finding       a problem that counts, and since when

Rules return Observations on every poll. The engine (engine.py) decides when one becomes a Finding.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Callable


class Status(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    NO_DATA = "no data"  # nothing to judge; not a pass

    @property
    def rank(self):
        """Severity for "worst of": no data < pass < warn < fail."""
        return _RANK[self]


_RANK = {Status.NO_DATA: -1, Status.PASS: 0, Status.WARN: 1, Status.FAIL: 2}


@dataclass(frozen=True)
class Observation:
    """What a rule sees on one subject right now."""

    subject: str  # e.g. "rt/lf/lowstate", "L_elbow", "left hand", "battery"
    status: Status
    message: str = ""  # e.g. "no message for 2.3 s"
    value: float | None = None  # the measured value, for the report
    limit: float | None = None  # the limit it was compared with


@dataclass(frozen=True)
class Rule:
    """One check.

    `check(snapshot, memory)` returns one Observation per subject it looked at, passing ones too, or
    None if there's nothing to judge (no data). `memory` is a dict the engine keeps for this rule, for
    anything it has to remember between polls, e.g. since when a joint hasn't changed.

    A problem counts once it has lasted `hold_s`, and clears once it has been gone for `clear_s`
    (seconds, on the source's clock). 0 means at once.
    """

    name: str  # stable id, e.g. "topic_flow" (used in reports and by the dashboard)
    title: str  # e.g. "Topics arriving"
    description: str
    check: Callable
    hold_s: float = 1.0 
    clear_s: float = 2.0


@dataclass(frozen=True)
class Finding:
    """A problem that counts (warn or fail). The screens list these as warnings."""

    rule: str
    subject: str
    status: Status
    message: str
    value: float | None
    limit: float | None
    since: float  # the source's clock when it started counting
