"""discovery/probes/, scan.py, scan_files.py: probes run side by side, a failing one is noted,
scans save and load (old bare-Snapshot files too), and the cameras and microphones probes read
their sources right. Fakes only: no robot, no relay, no network."""

import json
import os
import time

from h2_bridge.discovery.models import Endpoint, Participant, Probe, ScanSettings, Snapshot
from h2_bridge.discovery.probes import cameras, microphones
from h2_bridge.discovery.probes.cameras import CameraScan
from h2_bridge.discovery.probes.microphones import MicScan
from h2_bridge.discovery.scan import run_scan
from h2_bridge.discovery.scan_files import scan_from_dict, scan_to_dict

SETTINGS = ScanSettings("eth10", 0, 0.1, "http://relay:8090")
SNAPSHOT = Snapshot("2026-12-11T12:00:00+09:00", "thor", "eth10", 0, 10.0,
                    [Participant("p1", {"__ProcessName": "lowlevel"})],
                    [Endpoint("e1", "p1", "writer", "rt/lowstate", "unitree_hg::msg::dds_::LowState_")])


# ----- Scan -----
def test_probes_run_side_by_side_and_a_failing_one_is_noted():
    def slow(settings):
        time.sleep(0.3)
        return "slow done"

    def broken(settings):
        raise OSError("eth10 has no IPv4 address")

    probes = {"a": Probe("a", slow, None), "b": Probe("b", slow, None), "c": Probe("c", broken, None)}
    started = time.monotonic()
    scan = run_scan(SETTINGS, probes=probes)
    assert time.monotonic() - started < 0.55  # 2 x 0.3 s at the same time, not one after the other
    assert scan.results == {"a": "slow done", "b": "slow done"}
    assert scan.errors == {"c": "OSError: eth10 has no IPv4 address"}


def test_only_the_probes_named_run():
    ran = []
    probes = {n: Probe(n, lambda s, n=n: ran.append(n) or n, None) for n in ("dds", "cameras", "microphones")}
    scan = run_scan(SETTINGS, ["microphones", "dds"], probes=probes)
    assert sorted(ran) == ["dds", "microphones"]
    assert list(scan.results) == ["dds", "microphones"]  # PROBES' order


# ----- Files -----
def _scan_with_everything():
    probes = {
        "dds": Probe("dds", lambda s: SNAPSHOT, None),
        "cameras": Probe("cameras", lambda s: cameras.run(s, fetch=_fake_relay(), sys_dir="/nowhere", on_thor=True), None),
        "microphones": Probe("microphones", lambda s: (_ for _ in ()).throw(OSError("no IPv4")), None),
    }
    return run_scan(SETTINGS, probes=probes)


def test_a_scan_saves_and_loads_the_same():
    scan = _scan_with_everything()
    data = json.loads(json.dumps(scan_to_dict(scan)))  # through JSON, like the file
    back = scan_from_dict(data)
    assert back == scan
    assert isinstance(back.results["cameras"], CameraScan) and back.dds == SNAPSHOT
    assert back.errors == {"microphones": "OSError: no IPv4"}


def test_old_files_are_a_bare_snapshot_and_load_as_dds_only():
    from dataclasses import asdict

    old = asdict(SNAPSHOT)
    old["iface"] = old.pop("interface")  # an even older field name
    scan = scan_from_dict(old)
    assert scan.dds == SNAPSHOT and list(scan.results) == ["dds"]
    assert (scan.interface, scan.taken_at) == ("eth10", SNAPSHOT.taken_at)


# ----- Cameras -----
def _fake_relay(health=None, fake=False):
    listed = {"fake": fake, "cameras": [{"name": "head/0", "label": "left eye"}, {"name": "wrist/1", "label": "right wrist"}]}
    health = health or {"cameras": {
        "head/0": {"ok": True, "fps": 29.8, "width": 640, "height": 496, "frozen": False, "error": None},
        "wrist/1": None,  # never checked
    }}
    return lambda url: listed if url.endswith("/cameras") else health


def _fake_sys(tmp_path, devices):
    """A /sys/class/video4linux: name -> (the device's name, index, its driver module)."""
    sys_dir = tmp_path / "video4linux"
    for name, (device_name, index, driver) in devices.items():
        os.makedirs(sys_dir / name / "device")
        os.makedirs(tmp_path / "drivers" / driver, exist_ok=True)
        os.symlink(tmp_path / "drivers" / driver, sys_dir / name / "device" / "driver")
        (sys_dir / name / "name").write_text(device_name + "\n")
        (sys_dir / name / "index").write_text(f"{index}\n")
    return str(sys_dir)


# Like the Thor's /sys/class/video4linux (docs/cameras.md): one capture driver numbers cameras and parts together.
THOR_SYS = {
    "v4l-subdev0": ("nvcsi--4", 1, "tegra-nvcsi"),
    "v4l-subdev4": ("sgx-raw 3-0020", 5, "sgx-raw"),
    "video0": ("vi-output, sgx-raw 3-0020", 0, "tegra-camrtc-capture-vi"),
    "video1": ("vi-output, sgx-raw 3-0021", 6, "tegra-camrtc-capture-vi"),
    "video2": ("vi-output, sgx-raw 3-0022", 8, "tegra-camrtc-capture-vi"),
    "video3": ("vi-output, sgx-raw 3-0023", 10, "tegra-camrtc-capture-vi"),
}


def test_cameras_from_the_relay_and_the_thors_devices(tmp_path):
    sys_dir = _fake_sys(tmp_path, THOR_SYS)
    found = cameras.run(SETTINGS, fetch=_fake_relay(), sys_dir=sys_dir, on_thor=True)
    head, wrist, *devices = found.cameras
    assert (head.name, head.ok, head.fps, head.width, head.source) == ("head/0", True, 29.8, 640, "relay")
    assert (wrist.ok, wrist.note) == (None, "never checked")
    assert [d.name for d in devices] == ["video0", "video1", "video2", "video3"]  # parts left out
    assert (devices[1].device, devices[1].label) == ("/dev/video1", "head right eye (Argus sensor 1)")
    assert found.relay_answered and found.devices_listed


def test_a_usb_cameras_metadata_node_is_left_out(tmp_path):
    sys_dir = _fake_sys(tmp_path, {"video0": ("Integrated Camera", 0, "uvcvideo"),
                                   "video1": ("Integrated Camera", 1, "uvcvideo")})
    found = cameras.run(SETTINGS, fetch=_fake_relay(), sys_dir=sys_dir, on_thor=True)
    assert [c.name for c in found.cameras if c.source == "devices"] == ["video0"]


def test_cameras_without_the_relay_and_off_the_thor():
    def unreachable(url):
        raise OSError("connection refused")

    found = cameras.run(SETTINGS, fetch=unreachable, on_thor=False)
    assert found.cameras == () and not found.relay_answered and not found.devices_listed
    assert "wrist cameras (PC2) can't be seen" in found.relay_note
    assert "only on the Thor" in found.devices_note


def test_a_frozen_or_failed_relay_camera_says_why():
    health = {"cameras": {"head/0": {"ok": False, "fps": 0, "width": None, "height": None, "frozen": True,
                                     "error": "no picture"}, "wrist/1": None}}
    head = cameras.run(SETTINGS, fetch=_fake_relay(health), on_thor=False).cameras[0]
    assert (head.ok, head.note) == (False, "no picture, frozen")


# ----- Microphones -----
def test_the_microphone_stream_is_counted_into_its_rates():
    now = [0.0]

    def recv(timeout):  # one 5120-byte packet every 160 ms, like PC1's
        now[0] += 0.16
        return b"\0" * 5120

    sizes = microphones.count_packets(recv, 2.0, clock=lambda: now[0])
    stream = microphones.describe_stream("mic", "239.168.123.161:5555", sizes, 2.0)
    assert stream.packets == 13 and stream.packet_bytes == 5120
    assert abs(stream.sample_rate - 16000) < 1300  # 13 packets in 2 s ~ 16.6 kHz; 12.5 would be exactly 16 kHz
    assert stream.note == ""


def test_no_packets_means_the_microphone_may_be_off_not_missing():
    stream = microphones.describe_stream("mic", "239.168.123.161:5555", [], 2.0)
    assert (stream.packets, stream.sample_rate) == (0, None)
    assert "close interaction" in stream.note


def test_mic_scan_loads_back():
    scan = MicScan("eth10", "192.168.123.164", (microphones.describe_stream("mic", "g:1", [5120] * 12, 2.0),))
    from dataclasses import asdict

    assert microphones.load(json.loads(json.dumps(asdict(scan)))) == scan


# ----- Getters -----
class _FakeSdkClient:
    """Answers like the SDK; `missing`: no service listening (3102), like loco in development mode."""

    def __init__(self, missing=False):
        self.missing = missing

    def __getattr__(self, method):
        def call():
            if self.missing:
                return (3102, None) if method != "GetAvailableFsmIds" else (3102, None, None)
            return {"GetAvailableFsmIds": (0, [0, 1, 4], ["zero torque", "damping", "FixStand"]),
                    "CheckMode": (0, {"name": "ai", "form": "0"}),
                    "GetVolume": (0, {"volume": 60})}.get(method, (0, 4))
        return call


def _getters(loco_missing=False):
    from h2_bridge.discovery.probes import getters
    from h2_bridge.robot_queries import RobotQueries

    clients = {"motion_switcher": _FakeSdkClient(), "loco": _FakeSdkClient(loco_missing), "voice": _FakeSdkClient()}
    return getters.run(SETTINGS, queries=RobotQueries(clients=clients))


def test_every_allowlisted_getter_is_asked_once_and_summed_up():
    from h2_bridge.robot_queries import QUERIES

    found = _getters()
    assert [g.name for g in found.answers] == list(QUERIES)  # a getter added to QUERIES shows up by itself
    by = {g.name: g for g in found.answers}
    assert (by["fsm_id"].service, by["fsm_id"].method, by["fsm_id"].summary) == ("/api/sport", "GetFsmId", "4 (FixStand)")
    assert by["available_fsms"].summary == "3 states" and by["volume"].summary == "60"
    assert by["motion_mode"].summary == '{"name": "ai", "form": "0"}'


def test_in_development_mode_the_loco_getters_say_no_service():
    by = {g.name: g for g in _getters(loco_missing=True).answers}
    assert (by["fsm_id"].code, by["fsm_id"].value, by["fsm_id"].summary) == (3102, None, "")
    assert "not running" in by["fsm_id"].error
    assert by["volume"].code == 0  # the voice service still answers


def test_getter_scan_saves_and_loads_the_same():
    from dataclasses import asdict

    from h2_bridge.discovery.probes import getters

    found = _getters()
    assert getters.load(json.loads(json.dumps(asdict(found)))) == found


def test_init_dds_from_several_threads_starts_dds_once(monkeypatch):
    import sys
    import threading
    import types

    from h2_bridge import dds_setup

    started = []

    def slow_start(domain_id, interface):
        time.sleep(0.05)  # long enough for every thread to reach the check
        started.append((interface, domain_id))

    fake = types.ModuleType("channel")
    fake.ChannelFactoryInitialize = slow_start
    monkeypatch.setitem(sys.modules, "unitree_sdk2py.core.channel", fake)
    monkeypatch.setattr(dds_setup, "_initialized", None)
    threads = [threading.Thread(target=dds_setup.init_dds, args=("eth10", 0)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert started == [("eth10", 0)]


def test_prepare_runs_on_the_main_thread_first_and_a_failing_one_skips_only_its_probe():
    import threading

    log = []

    def prepare(settings):
        log.append(("prepare", threading.current_thread() is threading.main_thread()))

    def bad_prepare(settings):
        raise ImportError("half-loaded module")

    def run(settings):
        log.append(("run", threading.current_thread() is threading.main_thread()))
        return "ok"

    probes = {"a": Probe("a", run, None, prepare), "b": Probe("b", run, None, bad_prepare)}
    scan = run_scan(SETTINGS, probes=probes)
    assert log == [("prepare", True), ("run", False)]  # b never ran
    assert scan.results == {"a": "ok"} and scan.errors == {"b": "ImportError: half-loaded module"}



def test_modes_lists_the_states_with_their_gear_and_the_current_one():
    from rich.console import Console

    from h2_bridge.cli.discovery_tables import modes_table

    found = _getters()  # fake robot: FSMs 0, 1, 4; in FSM 4
    console = Console(width=120, record=True)
    console.print(modes_table(found))
    text = console.export_text()
    assert "FixStand" in text and "Ready" in text and "now" in text
    assert "3 states + 0 motion clips" in text


def test_modes_without_an_answer_says_why():
    from rich.console import Console

    from h2_bridge.cli.discovery_tables import modes_table

    console = Console(width=120, record=True)
    console.print(modes_table(_getters(loco_missing=True)))
    assert "didn't list its modes: service not running" in " ".join(console.export_text().split())


def test_old_scans_get_the_right_service_back():
    from dataclasses import asdict

    from h2_bridge.discovery.probes import getters

    saved = json.loads(json.dumps(asdict(_getters())))
    for answer in saved["answers"]:
        if answer["service"] == "/api/sport":
            answer["service"] = "/api/loco"  # what scans saved before the fix say
    by = {g.name: g for g in getters.load(saved).answers}
    assert by["fsm_id"].service == "/api/sport" and by["volume"].service == "/api/voice"
