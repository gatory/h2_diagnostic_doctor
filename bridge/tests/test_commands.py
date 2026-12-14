"""Commands from the dashboard: the allowlist, the key, one at a time, replies to the sender only. No robot."""

import json
import threading
import time

import pytest
from websockets.sync.client import connect

from h2_bridge.robot_commands import COMMANDS, CommandError, RobotCommands, check
from h2_bridge.robot_queries import RobotQueries, volume_of
from h2_bridge.control.command_key import BadKeyError, key_matches, load_key
from h2_bridge.control.desk import CommandDesk
from h2_bridge.control.service import MAX_WAITING
from h2_bridge.server.ws_server import WebSocketServer

KEY = "test-key-1234"


class FakeAudio:
    """The AudioClient's calls we use; records each one. `gate` (an Event) makes every call wait for it."""

    def __init__(self, code=0, volume=50, gate=None):
        self.calls = []
        self.code = code
        self.volume = volume
        self.gate = gate

    def _record(self, *call):
        if self.gate is not None:
            self.gate.wait(5)
        self.calls.append(call)

    def SetVolume(self, volume):
        self._record("SetVolume", volume)
        if self.code == 0:
            self.volume = volume
        return self.code

    def LedControl(self, r, g, b):
        self._record("LedControl", r, g, b)
        return self.code

    def GetVolume(self):
        self._record("GetVolume")
        return (0, {"volume": self.volume}) if self.code == 0 else (self.code, None)


class Replies:
    """A reply() for submit(): keeps every reply, parsed."""

    def __init__(self):
        self.got = []
        self.event = threading.Event()

    def __call__(self, text):
        self.got.append(json.loads(text))
        self.event.set()

    def wait(self, n=1, timeout=3.0):
        end = time.monotonic() + timeout
        while len(self.got) < n:
            assert time.monotonic() < end, f"only {len(self.got)} of {n} replies"
            time.sleep(0.005)
        return self.got


def command(name, args, key=KEY, cid="c1"):
    return json.dumps({"type": "command", "id": cid, "key": key, "name": name, "args": args})


def make_desk(key=KEY, live=True, audio=None, log=None, **kwargs):
    audio = audio or FakeAudio()
    desk = CommandDesk(key, live, robot=RobotCommands(client=audio),
                       queries=RobotQueries(clients={"voice": audio}), log=log, **kwargs)
    return desk, audio


# ---------------------------------------------------------------- robot_commands: the allowlist


def test_only_the_listed_commands_exist():
    assert set(COMMANDS) == {"set_volume", "set_led"}
    with pytest.raises(CommandError):
        check("SetFsmId", {})
    with pytest.raises(CommandError):
        check("Move", {"vx": 1})
    with pytest.raises(CommandError):
        check("say", {"text": "hi", "speaker_id": 1})  # no speech from the bridge


@pytest.mark.parametrize("name, args", [
    ("set_volume", {"volume": 101}),
    ("set_volume", {"volume": -1}),
    ("set_volume", {"volume": 50.5}),
    ("set_volume", {"volume": True}),
    ("set_volume", {}),
    ("set_led", {"r": 0, "g": 256, "b": 0}),
    ("set_led", {"r": 0, "g": 0}),
])
def test_out_of_range_arguments_are_refused(name, args):
    with pytest.raises(CommandError):
        check(name, args)


def test_commands_reach_the_audio_client():
    audio = FakeAudio()
    robot = RobotCommands(client=audio)
    assert robot.run("set_volume", {"volume": 40}).ok
    assert robot.run("set_led", {"r": 1, "g": 2, "b": 3}).ok
    assert audio.calls == [("SetVolume", 40), ("LedControl", 1, 2, 3)]
    assert not hasattr(robot, "client") and not hasattr(robot, "_client")  # the SDK client isn't handed out


def test_a_refused_command_sends_nothing():
    audio = FakeAudio()
    with pytest.raises(CommandError):
        RobotCommands(client=audio).run("set_volume", {"volume": 500})
    assert audio.calls == []


def test_volume_of_reads_the_sdks_shapes():
    queries = RobotQueries(clients={"voice": FakeAudio(volume=70)})
    assert volume_of(queries.ask("volume")) == 70
    assert volume_of(RobotQueries(clients={"voice": FakeAudio(code=3104)}).ask("volume")) is None


# ---------------------------------------------------------------- The key


def test_key_from_environment_or_env_file(tmp_path):
    env = tmp_path / ".env"
    assert load_key({}, env) is None  # nothing set: commands off
    env.write_text('# comment\nexport H2_COMMAND_KEY="from-the-file"\n')
    assert load_key({}, env) == "from-the-file"
    assert load_key({"H2_COMMAND_KEY": "from-the-environment"}, env) == "from-the-environment"
    with pytest.raises(BadKeyError):
        load_key({"H2_COMMAND_KEY": "short"}, env)


def test_key_matches():
    assert key_matches(KEY, KEY)
    assert not key_matches("wrong", KEY)
    assert not key_matches(None, KEY)
    assert not key_matches(KEY, None)  # no key on the bridge: nothing matches


# ---------------------------------------------------------------- CommandDesk


def test_commands_are_off_without_a_key():
    desk, audio = make_desk(key=None)
    with desk:
        replies = Replies()
        desk.submit(command("set_volume", {"volume": 30}), replies, "test")
        (reply,) = replies.wait()
    assert reply["status"] == "refused" and "H2_COMMAND_KEY" in reply["error"]
    assert ("SetVolume", 30) not in audio.calls
    assert desk.state()["enabled"] is False


def test_commands_are_off_on_a_replay():
    desk = CommandDesk(KEY, live=False)
    replies = Replies()
    desk.submit(command("set_volume", {"volume": 30}), replies, "test")
    assert replies.wait()[0]["status"] == "refused"
    assert desk.state()["enabled"] is False and "replay" in desk.state()["off_reason"]


def test_wrong_key_unknown_name_and_bad_args_are_refused():
    log = []
    desk, audio = make_desk(log=log.append)
    with desk:
        replies = Replies()
        desk.submit(command("set_volume", {"volume": 30}, key="nope-nope"), replies, "test")
        desk.submit(command("SetFsmId", {"id": 4}), replies, "test")
        desk.submit(command("set_volume", {"volume": 300}), replies, "test")
        got = replies.wait(3)
    assert [r["status"] for r in got] == ["refused"] * 3
    assert "key" in got[0]["error"] and "unknown command" in got[1]["error"]
    assert not any(call[0] == "SetVolume" for call in audio.calls)
    assert len(log) == 3 and all("key" not in entry or entry.get("key") is None for entry in log)
    assert KEY not in json.dumps(log)  # the key is never logged


def test_a_command_runs_and_the_volume_follows():
    log = []
    desk, audio = make_desk(log=log.append)
    with desk:
        replies = Replies()
        desk.submit(command("set_volume", {"volume": 35}), replies, "10.0.0.5:5000")
        (reply,) = replies.wait()
        assert reply == {"type": "reply", "protocol": 1, "id": "c1", "name": "set_volume", "status": "done",
                         "error": "", "code": 0, "seconds": reply["seconds"]}
        end = time.monotonic() + 3
        while (desk.state()["volume"] or {}).get("value") != 35:  # asked again right after the command
            assert time.monotonic() < end
            time.sleep(0.01)
    assert log[0]["who"] == "10.0.0.5:5000" and log[0]["args"] == {"volume": 35} and log[0]["status"] == "done"


def test_the_robots_error_is_reported_as_failed():
    desk, _ = make_desk(audio=FakeAudio(code=3104))
    with desk:
        replies = Replies()
        desk.submit(command("set_led", {"r": 0, "g": 0, "b": 255}), replies, "test")
        (reply,) = replies.wait()
    assert reply["status"] == "failed" and reply["code"] == 3104 and "timeout" in reply["error"]
    assert desk.state()["led"] is None  # only a colour the robot took is shown


def test_one_at_a_time_and_busy_when_too_many_wait():
    gate = threading.Event()
    desk, audio = make_desk(audio=FakeAudio(gate=gate))
    with desk:
        time.sleep(0.1)  # let the first volume poll start (it waits on the gate too)
        replies = Replies()
        for i in range(MAX_WAITING + 3):
            desk.submit(command("set_led", {"r": i, "g": 0, "b": 0}, cid=f"c{i}"), replies, "test")
        busy = [r for r in replies.got if r["status"] == "refused"]
        assert busy and all("busy" in r["error"] for r in busy)
        gate.set()
        got = replies.wait(MAX_WAITING + 3)
    done = [r for r in got if r["status"] == "done"]
    assert len(done) >= MAX_WAITING
    leds = [call[1] for call in audio.calls if call[0] == "LedControl"]
    assert leds == sorted(leds)  # in the order they were sent


def test_state_is_json_safe():
    desk, _ = make_desk()
    with desk:
        time.sleep(0.1)
        state = desk.state()
    json.dumps(state, allow_nan=False)
    assert state["enabled"] is True and state["volume"]["value"] == 50


def test_non_commands_are_ignored():
    desk, _ = make_desk()
    replies = Replies()
    for text in ("not json", "[1, 2]", json.dumps({"type": "hello"})):
        desk.submit(text, replies, "test")
    assert replies.got == []


# ---------------------------------------------------------------- Through the WebSocket server


def test_a_reply_goes_only_to_the_browser_that_asked():
    desk, _ = make_desk()
    with desk, WebSocketServer("127.0.0.1", 0, on_message=desk.submit) as server:
        url = f"ws://127.0.0.1:{server.port}"
        with connect(url) as asker, connect(url) as other:
            asker.send(command("set_volume", {"volume": 20}, cid="mine"))
            reply = json.loads(asker.recv(timeout=3))
            assert reply["type"] == "reply" and reply["id"] == "mine" and reply["status"] == "done"
            server.publish("snapshot")
            assert other.recv(timeout=3) == "snapshot"  # the other browser got no reply first
            assert asker.recv(timeout=3) == "snapshot"
