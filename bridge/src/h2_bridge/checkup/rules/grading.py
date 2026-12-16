"""grade(): grades a value as pass, warn or fail, without switching back and forth at a limit.

    status = grade(memory, "battery", spread, warn=50, fail=100, margin=10)
    status = grade(memory, "battery", soc, warn=20, fail=10, margin=2, higher_is_bad=False)

A value that reaches `warn` or `fail` counts at once. It only clears when it's `margin` back on the good
side. Example: a cell spread of 50 mV warns, and keeps warning until it's below 40 mV.
"""

from h2_bridge.checkup.models import Status


def grade(memory, subject, value, warn, fail, margin=0.0, higher_is_bad=True):
    """The Status for `value`, given the thresholds and what this subject's level was last time."""
    sign = 1 if higher_is_bad else -1  # flip so "bigger is worse" for both directions
    v, w, f = sign * value, sign * warn, sign * fail
    levels = memory.setdefault("grades", {})
    previous = levels.get(subject, Status.PASS)

    if v >= f or (previous == Status.FAIL and v >= f - margin):
        status = Status.FAIL
    elif v >= w or (previous.rank >= Status.WARN.rank and v >= w - margin):
        status = Status.WARN
    else:
        status = Status.PASS
    levels[subject] = status
    return status
