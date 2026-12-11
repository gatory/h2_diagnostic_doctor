"""The catalog: the robot's inputs by sense (robot/inputs.py), each checked against one scan.

`build_catalog(interfaces, getters, cameras, microphones)` takes the probes' results (None for one
the scan doesn't have) and says, for each input, whether the scan saw it, how to reach it and its
state in a few words. Pure, and worked out again on every `show`, so a better list also improves
old scans. Everything in the scan that the list doesn't name is counted as not catalogued.
"""

from dataclasses import dataclass

from h2_bridge.robot.inputs import CAMERA, FIELD, GETTER, INPUT_GROUPS, OUTPUT, SERVICE, STREAM, TOPIC


@dataclass(frozen=True)
class CatalogEntry:
    kind: str
    name: str
    what: str
    reach: str  # how to get at it: DDS name and type, URL, address, SDK call
    seen: bool | None  # None: this scan didn't look
    status: str  # its state in a few words: "sent (1 writer)", "no server", "ok, 30 fps"


@dataclass(frozen=True)
class CatalogGroup:
    name: str
    doc: str
    entries: tuple  # of CatalogEntry


@dataclass(frozen=True)
class Catalog:
    groups: tuple  # of CatalogGroup, in robot/inputs.py's order
    uncatalogued_topics: tuple  # short names the scan saw that the list doesn't name; () without DDS
    uncatalogued_services: tuple
    looked_at: tuple  # the probes this scan has ("dds", "getters", ...)


NOT_LOOKED = "not in this scan"


def _plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def _python_type(topic):
    """The topic's type, marked when the Python SDK has no class for it."""
    from h2_bridge.utils.sdk_type_lookup import lookup_type

    endpoints = topic.writers or topic.readers
    known = any(lookup_type(e.type_name) for e in endpoints)
    return ", ".join(topic.types) + ("" if known else " (not in the Python SDK)")


def _check_topic(item, found):
    if found is None:
        return "", None, NOT_LOOKED
    topic = found["topics"].get(item.name)
    if topic is None:
        if item.name in found["other"]:  # a DDS name without rt/ ("hight_map")
            return item.name, True, "on DDS"
        return "", False, "not seen"
    reach = f"{topic.dds_name} · {_python_type(topic)}"
    if topic.writers:
        return reach, True, f"sent ({_plural(len(topic.writers), 'writer')})"
    return reach, False, f"nobody sends ({_plural(len(topic.readers), 'reader')})"


def _check_field(item, found):
    reach = f"{item.in_topic} → {item.name}"
    if found is None:
        return reach, None, NOT_LOOKED
    topic = found["topics"].get(item.in_topic)
    if topic is not None and topic.writers:
        return reach, True, f"in {item.in_topic}"
    return reach, False, f"not seen ({item.in_topic} isn't sent)"


def _check_service(name, found):
    if found is None:
        return "", None, NOT_LOOKED
    service = found["services"].get(name)
    if service is None:
        return "", False, "not seen"
    reach = service.dds_topics[0]
    if service.servers:
        return reach, True, f"answers ({_plural(service.servers, 'server')})"
    return reach, False, f"no server ({_plural(service.clients, 'client')})"


def _check_getter(item, getters):
    if getters is None:
        return "", None, NOT_LOOKED
    answer = next((a for a in getters.answers if a.name == item.name), None)
    if answer is None:
        return "", None, "not asked"
    reach = f"{answer.service}: {answer.method}"
    if answer.code == 0:
        return reach, True, answer.summary
    return reach, False, f"no: {answer.error}"


def _check_camera(item, cameras):
    if cameras is None:
        return "", None, NOT_LOOKED
    by_name = {c.name: c for c in cameras.cameras}
    seen = by_name.get(item.name)
    if seen is not None:
        reach = f"{cameras.relay_url}/{item.name} (MJPEG)"
        if seen.ok:
            return reach, True, f"ok, {seen.fps:g} fps, {seen.width}x{seen.height}"
        return reach, seen.ok, seen.note or "no picture"
    device = by_name.get(item.device) if item.device else None
    if device is not None:
        return device.device, True, "device present; relay not answering"
    if cameras.relay_answered:
        return "", False, "the relay doesn't have it"
    return "", None, "relay not answering: can't tell"


def _check_stream(item, microphones):
    if microphones is None:
        return item.reach, None, NOT_LOOKED
    stream = next((s for s in microphones.streams if s.name == item.name), None)
    if stream is None:
        return item.reach, None, "not listened to"
    if stream.packets:
        return item.reach, True, f"{stream.packets_per_s:g} packets/s, ~{stream.sample_rate / 1000:.0f} kHz"
    return item.reach, False, "no packets: off? (close interaction sends none)"


def _check_output(item, found):
    _, seen, status = _check_service(item.through_service, found)
    if seen:
        status = f"can be set ({item.through_service} answers)"
    return item.reach, seen, status


def _check(item, found, getters, cameras, microphones):
    """(reach, seen, status) for one input."""
    if item.kind == TOPIC:
        return _check_topic(item, found)
    if item.kind == FIELD:
        return _check_field(item, found)
    if item.kind == SERVICE:
        return _check_service(item.name, found)
    if item.kind == GETTER:
        return _check_getter(item, getters)
    if item.kind == CAMERA:
        return _check_camera(item, cameras)
    if item.kind == STREAM:
        return _check_stream(item, microphones)
    if item.kind == OUTPUT:
        return _check_output(item, found)
    raise ValueError(f"unknown input kind {item.kind!r}")


def _index(interfaces):
    """The DDS lists by short name, for looking inputs up; None without DDS."""
    if interfaces is None:
        return None
    return {"topics": {t.name: t for t in interfaces.topics},
            "services": {s.name: s for s in interfaces.services},
            "other": set(interfaces.other)}


def _uncatalogued(found):
    if found is None:
        return (), ()
    named = {i.name for g in INPUT_GROUPS for i in g.inputs} | {i.in_topic for g in INPUT_GROUPS for i in g.inputs}
    named |= {i.through_service for g in INPUT_GROUPS for i in g.inputs}
    return (tuple(n for n in found["topics"] if n not in named),
            tuple(n for n in found["services"] if n not in named))


def build_catalog(interfaces=None, getters=None, cameras=None, microphones=None):
    """The catalog from one scan's results: `interfaces` is list_interfaces() of its DDS snapshot."""
    found = _index(interfaces)
    groups = tuple(
        CatalogGroup(group.name, group.doc, tuple(
            CatalogEntry(item.kind, item.name, item.what, *_check(item, found, getters, cameras, microphones))
            for item in group.inputs))
        for group in INPUT_GROUPS)
    topics, services = _uncatalogued(found)
    looked_at = tuple(name for name, result in
                      (("dds", interfaces), ("getters", getters), ("cameras", cameras), ("microphones", microphones))
                      if result is not None)
    return Catalog(groups, topics, services, looked_at)
