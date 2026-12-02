"""Conversions shared across the bridge.

    msg_to_dict(sdk_message)   # -> plain JSON-safe dicts/lists/numbers

It runs on every message the live source receives (~280/s, tens of thousands of
numbers), so it's written for speed (py-spy, 2026-12-02: one call per list item
was half the bridge's CPU). Two shortcuts, same output as the plain recursive version:
- a list of plain numbers is copied in one go instead of one call per item;
- each message class's field names are looked up once and kept (_FIELDS).
"""

import dataclasses
import math

# SDK message class -> its field names, filled in on first sight. A handful of classes, never cleared.
_FIELDS = {}

_INTS = {int, bool}  # never NaN/inf: copied as they are
_NUMBERS = {int, bool, float}


def msg_to_dict(obj):
    """SDK message -> plain JSON-safe data (dicts, lists, numbers; NaN/inf -> None)."""
    kind = type(obj)
    if kind is float:
        return obj if math.isfinite(obj) else None
    if kind is int or kind is bool or kind is str:
        return obj
    if kind is list or kind is tuple:
        return _sequence(obj)
    names = _FIELDS.get(kind)
    if names is None and dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        names = _FIELDS[kind] = tuple(f.name for f in dataclasses.fields(obj))
    if names is not None:
        return {name: msg_to_dict(getattr(obj, name)) for name in names}
    if isinstance(obj, (list, tuple)):  # a subclass of list/tuple
        return _sequence(obj)
    if isinstance(obj, (bytes, bytearray)):
        return list(obj)
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def _sequence(items):
    """A list/tuple -> list. Plain numbers in one step; anything else item by item."""
    kinds = set(map(type, items))
    if kinds <= _INTS:
        return list(items)
    if kinds <= _NUMBERS:
        if all(map(math.isfinite, items)):  # the usual case: no NaN/inf
            return list(items)
        return [x if math.isfinite(x) else None for x in items]
    return [msg_to_dict(x) for x in items]
