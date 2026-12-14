"""The command path's layers, each on its own: transport format, auth, service, log. No robot, no server.

The whole desk (all layers together, through the WebSocket server) is tested in test_commands.py.
"""

import json
import time

from fakes import FakeGateway
from h2_bridge.control.auth import KeyCheck
from h2_bridge.control.log import CommandLog
from h2_bridge.control.requests import MAX_ID, Reply, Request, parse_command
from h2_bridge.control.service import CommandService
from h2_bridge.utils import output_paths

KEY = "test-key-1234"


def request(name="set_volume", args=None, key=KEY, cid="c1", who="test"):
    return Request(cid, name, {"volume": 30} if args is None else args, key, who)


class Outcomes:
    """A finish() for the service: keeps (status, error, args) per request, in order."""

    def __init__(self):
        self.got = []

    def __call__(self, req, reply, status, error="", code=None, seconds=None, args=None):
        self.got.append((req.id, status, error, args))

    def wait(self, n, timeout=3.0):
        end = time.monotonic() + timeout
        while len(self.got) < n:
            assert time.monotonic() < end, f"only {len(self.got)} of {n} outcomes"
            time.sleep(0.005)
        return self.got


# ---------------------------------------------------------------- Transport format


def test_parse_command_keeps_the_shape_and_ignores_the_rest():
    text = json.dumps({"type": "command", "id": "c9", "key": KEY, "name": "set_led", "args": {"r": 1}})
    req = parse_command(text, "10.0.0.5:5000")
    assert (req.id, req.name, req.args, req.key, req.who) == ("c9", "set_led", {"r": 1}, KEY, "10.0.0.5:5000")
    for other in ("not json", "[1]", json.dumps({"type": "hello"})):
        assert parse_command(other, "x") is None


def test_parse_command_trims_long_ids_and_names():
    req = parse_command(json.dumps({"type": "command", "id": "i" * 100, "name": "n" * 100}), "x")
    assert req.id is None and len(req.name) == MAX_ID and req.args == {}


def test_the_key_never_shows_in_a_requests_repr():
    assert KEY not in repr(request())


def test_reply_to_json():
    assert json.loads(Reply("c1", "set_volume", "done", code=0, seconds=0.5).to_json()) == {
        "type": "reply", "protocol": 1, "id": "c1", "name": "set_volume", "status": "done",
        "error": "", "code": 0, "seconds": 0.5}


# ---------------------------------------------------------------- Auth


def test_key_check():
    assert KeyCheck(None).off_reason and "off" in KeyCheck(None).refusal(request())
    check = KeyCheck(KEY)
    assert check.off_reason is None
    assert check.refusal(request()) is None
    assert "wrong command key" in check.refusal(request(key="nope-nope"))
    assert "wrong command key" in check.refusal(request(key=None))


# ---------------------------------------------------------------- Service (fake gateway, no auth)


def test_service_runs_a_good_command_through_the_gateway():
    gateway, outcomes = FakeGateway(), Outcomes()
    service = CommandService(gateway, None, outcomes).start()
    try:
        service.take(request(args={"volume": 40}), None)
        assert outcomes.wait(1) == [("c1", "done", "", {"volume": 40})]
    finally:
        service.stop()
    assert gateway.sent == [("set_volume", {"volume": 40})]


def test_service_refuses_bad_args_and_unknown_names_before_the_gateway():
    gateway, outcomes = FakeGateway(), Outcomes()
    service = CommandService(gateway, None, outcomes)  # not started: refusals happen in take()
    service.take(request(args={"volume": 300}), None)
    service.take(request(name="SetFsmId", args={"id": 4}), None)
    assert [status for _, status, _, _ in outcomes.got] == ["refused", "refused"]
    assert "unknown command" in outcomes.got[1][2]
    assert gateway.sent == []


def test_service_without_a_gateway_refuses_with_the_reason():
    outcomes = Outcomes()
    CommandService(None, None, outcomes, robot_error="no voice client").take(request(), None)
    assert outcomes.got == [("c1", "refused", "no voice client", {"volume": 30})]


def test_service_reports_the_robots_error_as_failed():
    outcomes = Outcomes()
    service = CommandService(FakeGateway(code=3104), None, outcomes).start()
    try:
        service.take(request(name="set_led", args={"r": 0, "g": 0, "b": 9}), None)
        (_, status, error, _), = outcomes.wait(1)
    finally:
        service.stop()
    assert status == "failed" and "timeout" in error
    assert service.state()["led"] is None


# ---------------------------------------------------------------- Log (repository)


def test_command_log_writes_one_json_line_per_entry_and_echoes(tmp_path, monkeypatch):
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)
    echoed = []
    log = CommandLog("test0", echo=echoed.append)
    assert log.path is None  # no command, no file
    log({"name": "set_volume", "status": "done"})
    log({"name": "set_led", "status": "refused"})
    lines = log.path.read_text().splitlines()
    assert [json.loads(line)["name"] for line in lines] == ["set_volume", "set_led"]
    assert log.path.is_relative_to(tmp_path) and log.path.suffix == ".jsonl"
    assert [e["status"] for e in echoed] == ["done", "refused"]
