"""discovery/interfaces.py: a discovery scan sorted into topics, services and actions. Fake scans, no robot.

The fake scan mirrors what the 2026-11-23 scan of the H2 holds: Unitree topics, a program's parameter
services, Unitree RPC services with and without a server, plain DDS topics; plus one action
(the H2 has none, but the rules should find one).
"""

from h2_bridge.discovery.models import Endpoint, Participant, Snapshot
from h2_bridge.discovery.interfaces import _get_short_name, _get_short_type, list_interfaces

ROBOT, BMS_NODE, CLIENT = "p-robot", "p-bms", "p-client"


def scan(*endpoints):
    """A Snapshot from (participant, kind, topic, type) tuples."""
    eps = [Endpoint(f"e{i}", p, kind, topic, typ) for i, (p, kind, topic, typ) in enumerate(endpoints)]
    return Snapshot("2026-12-11T10:00:00+00:00", "test", "test0", 0, 1.0,
                    [Participant(k) for k in (ROBOT, BMS_NODE, CLIENT)], eps)


LOWSTATE = "unitree_hg::msg::dds_::LowState_"
REQUEST, RESPONSE = "unitree_api::msg::dds_::Request_", "unitree_api::msg::dds_::Response_"
GET_REQ = "rcl_interfaces::srv::dds_::GetParameters_Request_"
GET_REP = "rcl_interfaces::srv::dds_::GetParameters_Response_"
GOAL_REQ = "example_interfaces::action::dds_::Fibonacci_SendGoal_Request_"

H2 = scan(
    (ROBOT, "writer", "rt/lf/lowstate", LOWSTATE),
    (CLIENT, "reader", "rt/lf/lowstate", LOWSTATE),
    (ROBOT, "writer", "rt/lowcmd", "unitree_hg::msg::dds_::LowCmd_"),
    # a program's parameter service (standard): it reads requests, writes replies
    (BMS_NODE, "reader", "rq/bms_ctr_node/get_parametersRequest", GET_REQ),
    (BMS_NODE, "writer", "rr/bms_ctr_node/get_parametersReply", GET_REP),
    # Unitree RPC: voice has a server and a client; loco only a client (development mode)
    (ROBOT, "reader", "rt/api/voice/request", REQUEST),
    (ROBOT, "writer", "rt/api/voice/response", RESPONSE),
    (CLIENT, "writer", "rt/api/voice/request", REQUEST),
    (CLIENT, "writer", "rt/api/loco/request", REQUEST),
    (CLIENT, "reader", "rt/api/loco/response", RESPONSE),
    # an action
    (ROBOT, "reader", "rq/fibonacci/_action/send_goalRequest", GOAL_REQ),
    (ROBOT, "writer", "rt/fibonacci/_action/feedback", "example_interfaces::action::dds_::Fibonacci_FeedbackMessage_"),
    (ROBOT, "writer", "rt/fibonacci/_action/status", "action_msgs::msg::dds_::GoalStatusArray_"),
    # no short name
    (ROBOT, "writer", "hight_map", "unitree_go::msg::dds_::HeightMap_"),
    (ROBOT, "writer", "ros_discovery_info", "rmw_dds_common::msg::dds_::ParticipantEntitiesInfo_"),
)


def test_names_and_types_in_short_form():
    assert _get_short_name("rt/lf/lowstate") == "/lf/lowstate"
    assert _get_short_name("hight_map") is None
    assert _get_short_type(LOWSTATE) == "unitree_hg/msg/LowState"
    assert _get_short_type("not_a_dds_type") == "not_a_dds_type"


def test_topics_leave_out_service_and_action_topics():
    found = list_interfaces(H2)
    assert [t.name for t in found.topics] == ["/lf/lowstate", "/lowcmd"]
    lowstate = found.topics[0]
    assert lowstate.dds_name == "rt/lf/lowstate" and lowstate.types == ("unitree_hg/msg/LowState",)
    assert (len(lowstate.writers), len(lowstate.readers)) == (1, 1)


def test_services_standard_and_unitree_with_servers_and_clients():
    services = {s.name: s for s in list_interfaces(H2).services}
    assert list(services) == ["/api/loco", "/api/voice", "/bms_ctr_node/get_parameters"]

    params = services["/bms_ctr_node/get_parameters"]
    assert (params.kind, params.type, params.servers, params.clients) == \
        ("standard", "rcl_interfaces/srv/GetParameters", 1, 0)
    assert params.dds_topics == ("rq/bms_ctr_node/get_parametersRequest", "rr/bms_ctr_node/get_parametersReply")

    voice, loco = services["/api/voice"], services["/api/loco"]
    assert (voice.kind, voice.type, voice.servers, voice.clients) == ("unitree", None, 1, 1)
    assert (loco.servers, loco.clients) == (0, 1)  # asked, but nobody answers


def test_a_service_seen_only_by_its_reply_still_counts():
    found = list_interfaces(scan((BMS_NODE, "writer", "rr/node/list_parametersReply",
                            "rcl_interfaces::srv::dds_::ListParameters_Response_")))
    (only,) = found.services
    assert (only.name, only.type, only.servers) == ("/node/list_parameters", "rcl_interfaces/srv/ListParameters", 0)


def test_actions_are_grouped_by_their_action_topics():
    (action,) = list_interfaces(H2).actions
    assert (action.name, action.type, action.servers, action.clients) == \
        ("/fibonacci", "example_interfaces/action/Fibonacci", 1, 0)
    assert len(action.dds_topics) == 3


def test_dds_topics_without_a_short_name_are_kept_apart():
    assert list_interfaces(H2).other == ("hight_map", "ros_discovery_info")


def test_an_empty_scan():
    found = list_interfaces(scan())
    assert found.topics == found.services == found.actions == found.other == ()


def test_service_types_come_from_either_topic_and_say_which_ending_to_drop():
    from h2_bridge.discovery.interfaces import _get_service_short_type

    assert _get_service_short_type(GET_REQ) == _get_service_short_type(GET_REP) == "rcl_interfaces/srv/GetParameters"
    assert _get_service_short_type(GOAL_REQ) == "example_interfaces/action/Fibonacci"


def test_an_actions_services_are_not_listed_as_services():
    found = list_interfaces(H2)
    assert not any("_action" in s.name for s in found.services)
    assert not any("_action" in t.name for t in found.topics)
