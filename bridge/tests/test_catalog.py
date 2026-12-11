"""discovery/catalog.py: the robot's inputs by kind (robot/inputs.py), checked against one scan.
Fake probe results shaped like the 2026-12-11 robot scans, no robot."""

from argparse import Namespace

from h2_bridge.discovery.catalog import NOT_LOOKED, build_catalog
from h2_bridge.discovery.interfaces import list_interfaces
from h2_bridge.discovery.models import Endpoint, Participant, Snapshot
from h2_bridge.discovery.probes.cameras import CameraScan, CameraSeen
from h2_bridge.discovery.probes.getters import GetterAnswer, GetterScan
from h2_bridge.discovery.probes.microphones import MicScan, MicStream
from h2_bridge.robot.inputs import FIELD, INPUT_GROUPS, KINDS, OUTPUT
from h2_bridge.robot.sensors import MIC_NAME

ROBOT, CLIENT = "p-robot", "p-client"
LOWSTATE = "unitree_hg::msg::dds_::LowState_"
REQUEST = "unitree_api::msg::dds_::Request_"


def _interfaces(development_mode=False):
    endpoints = [
        (ROBOT, "writer", "rt/lf/lowstate", LOWSTATE),
        (CLIENT, "reader", "rt/utlidar/range_info", "geometry_msgs::msg::dds_::PointStamped_"),  # nobody sends
        (ROBOT, "writer", "rt/gpt_state", "std_msgs::msg::dds_::String_"),  # not in the list
        (ROBOT, "reader", "rt/api/voice/request", REQUEST),
        (CLIENT, "writer", "rt/api/sport/request", REQUEST),
    ]
    if not development_mode:
        endpoints.append((ROBOT, "reader", "rt/api/sport/request", REQUEST))
    eps = [Endpoint(f"e{i}", p, kind, topic, typ) for i, (p, kind, topic, typ) in enumerate(endpoints)]
    snapshot = Snapshot("2026-12-11T15:17:04-08:00", "test", "eth10", 0, 10.0,
                        [Participant(ROBOT), Participant(CLIENT)], eps)
    return list_interfaces(snapshot)


def _getters(development_mode=False):
    if development_mode:
        fsm = GetterAnswer("fsm_id", "/api/sport", "GetFsmId", "", 3102, "service not running", 1.0, None, "")
    else:
        fsm = GetterAnswer("fsm_id", "/api/sport", "GetFsmId", "", 0, "", 0.001, 4, "4 (FixStand)")
    volume = GetterAnswer("volume", "/api/voice", "GetVolume", "", 0, "", 0.001, 85, "85")
    return GetterScan(1.0, (fsm, volume))


def _cameras(relay_answered=True):
    head = CameraSeen("head/0", "left eye", "relay", ok=True, width=640, height=496, fps=30.0)
    device = CameraSeen("video0", "head left eye", "devices", device="/dev/video0")
    seen = (head, device) if relay_answered else (device,)
    return CameraScan("http://127.0.0.1:8090", relay_answered, "", True, "", seen)


def _microphones(packets=12):
    stream = MicStream(MIC_NAME, "239.168.123.161:5555", 2.0, packets, 5120 if packets else None,
                       6.0 if packets else None, 16000 if packets else None, "")
    return MicScan("eth10", "192.168.123.164", (stream,))


def _entries(catalog):
    return {e.name: e for g in catalog.groups for e in g.entries}


def test_each_kind_of_input_is_checked_against_the_scan():
    entries = _entries(build_catalog(_interfaces(), _getters(), _cameras(), _microphones()))

    lowstate = entries["/lf/lowstate"]
    assert (lowstate.seen, lowstate.status) == (True, "sent (1 writer)")
    assert lowstate.reach == "rt/lf/lowstate · unitree_hg/msg/LowState"  # in the Python SDK: no mark
    assert (entries["motor_state"].seen, entries["motor_state"].status) == (True, "in /lf/lowstate")
    assert (entries["/utlidar/range_info"].seen, entries["/utlidar/range_info"].status) == (False, "nobody sends (1 reader)")
    assert entries["/api/sport"].status == "answers (1 server)"
    assert (entries["fsm_id"].seen, entries["fsm_id"].status, entries["fsm_id"].reach) == (True, "4 (FixStand)", "/api/sport: GetFsmId")
    assert (entries["head/0"].seen, entries["head/0"].status) == (True, "ok, 30 fps, 640x496")
    assert entries["head/0"].reach == "http://127.0.0.1:8090/head/0 (MJPEG)"
    assert entries[MIC_NAME].seen and entries[MIC_NAME].status == "6 packets/s, ~16 kHz"
    assert (entries["light strip"].seen, entries["light strip"].status) == (True, "can be set (/api/voice answers)")
    assert (entries["/lf/bmsstate"].seen, entries["/lf/bmsstate"].status) == (False, "not seen")


def test_in_development_mode_the_walking_controller_is_not_seen():
    entries = _entries(build_catalog(_interfaces(development_mode=True), _getters(development_mode=True)))
    assert (entries["/api/sport"].seen, entries["/api/sport"].status) == (False, "no server (1 client)")
    assert (entries["fsm_id"].seen, entries["fsm_id"].status) == (False, "no: service not running")
    assert entries["volume"].seen and entries["light strip"].seen  # the voice service still answers


def test_a_probe_the_scan_doesnt_have_is_not_a_no():
    catalog = build_catalog()
    assert all(e.seen is None for g in catalog.groups for e in g.entries)
    assert _entries(catalog)["/lf/lowstate"].status == NOT_LOOKED
    assert catalog.looked_at == () and catalog.uncatalogued_topics == ()


def test_without_the_relay_a_head_camera_still_shows_by_its_device():
    entries = _entries(build_catalog(cameras=_cameras(relay_answered=False)))
    assert (entries["head/0"].seen, entries["head/0"].reach) == (True, "/dev/video0")
    assert (entries["wrist/0"].seen, entries["wrist/0"].status) == (None, "relay not answering: can't tell")


def test_a_silent_microphone_is_not_seen_and_says_it_may_be_off():
    entry = _entries(build_catalog(microphones=_microphones(packets=0)))[MIC_NAME]
    assert entry.seen is False and "close interaction" in entry.status


def test_what_the_list_doesnt_name_is_counted():
    catalog = build_catalog(_interfaces())
    assert catalog.uncatalogued_topics == ("/gpt_state",)  # /lf/lowstate is named (also as fields' topic)
    assert catalog.uncatalogued_services == ()
    assert catalog.looked_at == ("dds",)


def test_the_input_list_is_well_formed():
    names = [i.name for g in INPUT_GROUPS for i in g.inputs]
    assert len(names) == len(set(names))
    for item in (i for g in INPUT_GROUPS for i in g.inputs):
        assert item.kind in KINDS
        assert (item.in_topic is not None) == (item.kind == FIELD)
        assert (item.through_service is not None) == (item.kind == OUTPUT)


def test_discovery_shows_the_catalog_unless_a_list_is_picked():
    from h2_bridge.cli.discovery_commands import _LISTS, _picked

    def args(**flags):
        return Namespace(**{"all": False} | {what: False for what in _LISTS} | flags)

    assert _picked(args()) == ["catalog"]
    assert _picked(args(topics=True, cameras=True)) == ["topics", "cameras"]
    assert _picked(args(all=True)) == list(_LISTS)
