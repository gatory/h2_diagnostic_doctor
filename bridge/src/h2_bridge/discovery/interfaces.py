"""Views of a discovery Snapshot: its interfaces (topics, services, actions) and its participants.

    found = list_interfaces(snapshot)
    found.topics      # [Topic("/lf/lowstate", "rt/lf/lowstate", ("unitree_hg/msg/LowState",), writers, readers), ...]
    found.services    # [Service("/bms_ctr_node/get_parameters", "standard", ...), Service("/api/sport", "unitree", ...)]
    found.actions     # [Action("/fibonacci", ...)]  (ROS 2's tutorial action, as in the tests)
    found.other       # DDS topics outside the naming rules, e.g. "hight_map", "ros_discovery_info"

    group_by_topic(snapshot)                  {DDS topic: {"types", "writers", "readers"}}  (show -e)
    group_endpoints_by_participant(snapshot)  {participant key: [Endpoint, ...]}
    get_participant_ips(participant)          ["192.168.123.161"]

Every interface has a DDS name (what's on the wire) and a short name (what's shown). The naming
rules below are the ones the robot's programs use, from ROS 2's conventions for DDS:

    topic     /name    ->  DDS topic  rt/name
    service   /name    ->  DDS topics rq/nameRequest  (clients write, the server reads)
                                      rr/nameReply    (the server writes, clients read)
    action    /name    ->  services   /name/_action/send_goal, cancel_goal, get_result
                           topics     /name/_action/feedback, status
    type      pkg/msg/Name  ->  pkg::msg::dds_::Name_   (services: Name_Request_ / Name_Response_)

Services come in two kinds:
    "standard"  the rq/ + rr/ pair above (e.g. a node's parameter services: /bms_ctr_node/get_parameters)
    "unitree"   Unitree's RPC: plain topics rt/api/<service>/request and /response, one generic
                type (unitree_api Request_/Response_) with the call picked by an api_id inside;
                listed as /api/<service>

The file builds up: naming rules -> names and types -> grouping a snapshot -> sorting one DDS topic
-> building each kind of interface -> list_interfaces(); then the participants' views.
Pure: a Snapshot in, plain data out (no DDS, no files), so it works on a live scan and a saved one alike.
The result's dataclasses (Interfaces, Topic, Service, Action) are in models.py.
"""

from h2_bridge.discovery.models import Action, Interfaces, Service, Topic

# ----- Naming rules -----
# Topics
TOPIC_PREFIX = "rt/"  # topic /name -> rt/name

# Services (standard)
REQUEST_PREFIX, REQUEST_SUFFIX = "rq/", "Request"  # service /name request -> rq/nameRequest
REPLY_PREFIX, REPLY_SUFFIX = "rr/", "Reply"  # service /name reply   -> rr/nameReply
SERVICE_TYPE_ENDINGS = ("_SendGoal_Request", "_Request", "_Response")  # removed from a service's type; longest first

# Actions
ACTION_MARK = "/_action/"  # action /name: its topics and services all contain /name/_action/
ACTION_GOAL = ACTION_MARK + "send_goal"  # the action's send_goal service (its type names the action)
ACTION_PREFIXES = (TOPIC_PREFIX, REQUEST_PREFIX, REPLY_PREFIX)  # an action's topics and services use all three

# Services (Unitree RPC)
UNITREE_PREFIX = TOPIC_PREFIX + "api/"  # rt/api/<service>/request and /response
UNITREE_REQUEST, UNITREE_RESPONSE = "/request", "/response"
UNITREE_NAME_PREFIX = "/api/"  # shown as /api/<service>

# Types
DDS_TYPE_SEPARATOR, SHORT_TYPE_SEPARATOR = "::", "/"
DDS_TYPE_MARK = "dds_"  # the namespace DDS adds; dropped
DDS_TYPE_SUFFIX = "_"  # the trailing underscore DDS adds; dropped

# Service kinds (Service.kind)
STANDARD, UNITREE = "standard", "unitree"


# ----- Names & types -----
def _strip_affixes(text, prefix, suffix):
    """Return strin between prefix and suffix"""
    if text.startswith(prefix) and text.endswith(suffix) and len(text) > len(prefix) + len(suffix):
        return text[len(prefix):len(text) - len(suffix)]
    return None


def _get_short_name(dds_topic):
    """A topic's short name ("rt/lf/lowstate" -> "/lf/lowstate")."""
    if dds_topic.startswith(TOPIC_PREFIX):
        return "/" + dds_topic.removeprefix(TOPIC_PREFIX)
    return None


def _get_short_type(dds_type):
    """A type's short name ("unitree_hg::msg::dds_::LowState_" -> "unitree_hg/msg/LowState").

    A name that isn't in the pkg::kind::dds_::Name_ form comes back unchanged.
    """
    parts = [p for p in dds_type.split(DDS_TYPE_SEPARATOR) if p != DDS_TYPE_MARK]
    if len(parts) < 2:
        return dds_type
    parts[-1] = parts[-1].removesuffix(DDS_TYPE_SUFFIX)
    return SHORT_TYPE_SEPARATOR.join(parts)


def _get_service_short_type(dds_type):
    """A service's or action's short type, from the type of either of its topics: the ending says which
    one it was ("..GetParameters_Request_" / "..GetParameters_Response_" -> "rcl_interfaces/srv/GetParameters",
    "..Fibonacci_SendGoal_Request_" -> "example_interfaces/action/Fibonacci")."""
    short = _get_short_type(dds_type)
    for ending in SERVICE_TYPE_ENDINGS:
        if short.endswith(ending):
            return short.removesuffix(ending)
    return short


def _get_action_short_name(dds_topic):
    """The action a DDS topic belongs to ("rq/fibonacci/_action/send_goalRequest" -> "/fibonacci"), or None."""
    for prefix in ACTION_PREFIXES:
        if dds_topic.startswith(prefix) and ACTION_MARK in dds_topic:
            return "/" + dds_topic.removeprefix(prefix).split(ACTION_MARK, 1)[0]
    return None


# ----- Grouping a snapshot -----
def group_by_topic(snapshot):
    """A Snapshot's endpoints by DDS topic: {DDS topic: {"types": {DDS type, ...}, "writers": [Endpoint, ...],
    "readers": [Endpoint, ...]}}. A topic with readers but no writers: someone listens for data nobody
    sends (e.g. a command topic with no controller)."""
    index = {}
    for e in snapshot.endpoints:
        entry = index.setdefault(e.topic_name, {"types": set(), "writers": [], "readers": []})
        entry["types"].add(e.type_name)
        entry[e.kind + "s"].append(e)  # "writer" -> "writers"
    return index


def _count_participants(index, dds_topic, kind):
    """How many programs (participants) have a `kind` ("writers"/"readers") on `dds_topic`; 0 if it wasn't seen."""
    return len({e.participant_key for e in index.get(dds_topic, {}).get(kind, [])})


def _first_type(index, *dds_topics):
    """The first DDS type found on any of `dds_topics`, in that order (the smallest if one has several), or None."""
    for dds_topic in dds_topics:
        types = index.get(dds_topic, {}).get("types")
        if types:
            return min(types)
    return None


# ----- Sorting one DDS topic -----
def _sort_topic(dds_topic):
    """(what it belongs to, its short name): one of
        ("action", "/fibonacci")         any topic or service of an action
        ("service", "/node/get_params")  a standard service's request or reply topic
        ("unitree", "sport")             a Unitree RPC service's request or response topic
        ("topic", "/lf/lowstate")        a plain topic
        ("other", None)                  outside the naming rules
    Checked in this order: an action's services are also rq/ / rr/ topics, and Unitree's are also rt/ topics.
    """
    action = _get_action_short_name(dds_topic)
    if action:
        return "action", action
    service = (_strip_affixes(dds_topic, REQUEST_PREFIX, REQUEST_SUFFIX)
               or _strip_affixes(dds_topic, REPLY_PREFIX, REPLY_SUFFIX))
    if service:
        return "service", "/" + service
    unitree = (_strip_affixes(dds_topic, UNITREE_PREFIX, UNITREE_REQUEST)
               or _strip_affixes(dds_topic, UNITREE_PREFIX, UNITREE_RESPONSE))
    if unitree:
        return "unitree", unitree
    name = _get_short_name(dds_topic)
    if name:
        return "topic", name
    return "other", None


# ----- Building each kind of interface -----
def _build_topic(index, dds_topic):
    entry = index[dds_topic]
    return Topic(_get_short_name(dds_topic), dds_topic, tuple(sorted(_get_short_type(t) for t in entry["types"])),
                 tuple(entry["writers"]), tuple(entry["readers"]))


def _build_service(index, name):
    """A standard service: servers read rq/<name>Request, clients write it."""
    request = f"{REQUEST_PREFIX}{name[1:]}{REQUEST_SUFFIX}"
    reply = f"{REPLY_PREFIX}{name[1:]}{REPLY_SUFFIX}"
    dds_type = _first_type(index, request, reply)
    return Service(name, STANDARD, _get_service_short_type(dds_type) if dds_type else None,
                   _count_participants(index, request, "readers"), _count_participants(index, request, "writers"),
                   (request, reply))


def _build_unitree_service(index, service):
    """A Unitree RPC service: servers read rt/api/<service>/request, clients write it. Its type is generic: None."""
    request = f"{UNITREE_PREFIX}{service}{UNITREE_REQUEST}"
    reply = f"{UNITREE_PREFIX}{service}{UNITREE_RESPONSE}"
    return Service(f"{UNITREE_NAME_PREFIX}{service}", UNITREE, None,
                   _count_participants(index, request, "readers"), _count_participants(index, request, "writers"),
                   (request, reply))


def _build_action(index, name, dds_topics):
    """An action: servers read its send_goal requests, clients write them; its type comes from that service."""
    goal = f"{REQUEST_PREFIX}{name[1:]}{ACTION_GOAL}{REQUEST_SUFFIX}"
    dds_type = _first_type(index, goal)
    return Action(name, _get_service_short_type(dds_type) if dds_type else None,
                  _count_participants(index, goal, "readers"), _count_participants(index, goal, "writers"),
                  tuple(sorted(dds_topics)))


# ----- All interfaces -----
def list_interfaces(snapshot):
    """Sort a discovery Snapshot into its topics, services and actions (each list by name), and the rest."""
    index = group_by_topic(snapshot)
    topics, services, unitree, actions, other = [], set(), set(), {}, []
    for dds_topic in index:
        kind, name = _sort_topic(dds_topic)
        if kind == "action":
            actions.setdefault(name, set()).add(dds_topic)
        elif kind == "service":
            services.add(name)
        elif kind == "unitree":
            unitree.add(name)
        elif kind == "topic":
            topics.append(_build_topic(index, dds_topic))
        else:
            other.append(dds_topic)

    built_services = [_build_service(index, n) for n in services] + [_build_unitree_service(index, s) for s in unitree]
    built_actions = [_build_action(index, n, t) for n, t in actions.items()]
    return Interfaces(
        topics=tuple(sorted(topics, key=lambda t: t.name)),
        services=tuple(sorted(built_services, key=lambda s: s.name)),
        actions=tuple(sorted(built_actions, key=lambda a: a.name)),
        other=tuple(sorted(other)),
    )


# ----- Participants -----
def group_endpoints_by_participant(snapshot):
    """Group a Snapshot's endpoints by the participant that owns them.

    Returns {participant_key: [Endpoint, ...]}; participants with no endpoints are left out.
    """
    owned = {}
    for e in snapshot.endpoints:
        owned.setdefault(e.participant_key, []).append(e)
    return owned


def get_participant_ips(participant):
    """The unicast IP addresses a participant announced, e.g. ["192.168.123.161"].

    Reads CycloneDDS's __NetworkAddresses property, which looks like
    "udp/239.255.0.1:7400@3,udp/192.168.123.161:49394@3". Multicast group
    addresses (224.x to 239.x) are shared by everyone, so they're skipped.
    Empty if the property is missing (e.g. a non-CycloneDDS program).
    """
    ips = []
    for address in participant.properties.get("__NetworkAddresses", "").split(","):
        # "udp/192.168.123.161:49394@3" -> "192.168.123.161"
        if "/" not in address or ":" not in address:
            continue
        ip = address.split("/", 1)[1].rsplit(":", 1)[0]
        first_octet = ip.split(".")[0]
        if first_octet.isdigit() and 224 <= int(first_octet) <= 239:
            continue
        if ip not in ips:
            ips.append(ip)
    return ips
