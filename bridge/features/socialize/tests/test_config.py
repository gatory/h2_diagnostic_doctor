"""config.toml picks stages by name; an overlay file swaps them without code changes."""

import pytest

import config as config_file
import stages
from config import HERE
from language import language_of
from settings import Settings


def no_robot():
    raise AssertionError("an offline stage asked for the robot")


def test_robot_config_names_robot_stages():
    names = config_file.load()["stages"]
    assert names["ears"] == "unitree_asr" and names["brain"] == "ollama" and names["lights"] == "led"
    assert names["voices"] == {"en": "kokoro", "zh": "tts_maker"}


def test_offline_overlay_builds_without_the_robot():
    built = config_file.build_stages(config_file.load(HERE / "offline.toml"), no_robot)
    assert isinstance(built.brain, stages.EchoBrain)
    assert isinstance(built.voices["en"], stages.PrintVoice)
    assert isinstance(built.voices["zh"], stages.PrintVoice)
    assert built.names["voice_zh"] == "print"


def test_overlay_keeps_what_it_doesnt_mention():
    config = config_file.load(HERE / "offline.toml")
    assert config["brain"]["ollama"]["model"]  # from config.toml
    assert config["gate"]["remote"]["buttons"]


def test_one_language_can_have_its_own_voice():
    config = config_file.load(HERE / "offline.toml")
    config["stages"]["voices"] = {"en": "print", "zh": "tts_maker"}
    opened = []

    class FakeRobot:
        pass

    def robot():
        opened.append(True)
        return FakeRobot()

    built = config_file.build_stages(config, robot)
    assert isinstance(built.voices["en"], stages.PrintVoice)
    assert isinstance(built.voices["zh"], stages.TtsMakerVoice)
    assert built.voices["zh"].speaker_id == 0
    assert opened


def test_unknown_stage_name_says_what_is_known():
    config = config_file.load(HERE / "offline.toml")
    config["stages"]["brain"] = "hal9000"
    with pytest.raises(ValueError, match="unknown brain 'hal9000'.*echo, ollama, vllm"):
        config_file.build_stages(config, no_robot)


def test_settings_come_from_the_mode_table():
    settings = config_file.settings_from(config_file.load())
    assert isinstance(settings, Settings)
    assert "hello" in settings.greeting_words
    assert isinstance(settings.greeting_words, tuple)


def test_unknown_mode_key_is_refused():
    with pytest.raises(ValueError, match="silense_s"):
        config_file.settings_from({"mode": {"silense_s": 3}})


def test_ollama_brain_reads_the_prompt_file_with_never():
    brain = stages.OllamaBrain({"model": "m"})
    assert "NEVER diagnose conditions" in brain.system
    assert "ALWAYS diagnose" not in brain.system


@pytest.mark.parametrize("text, language", [("hello there", "en"), ("你好，我叫珀尔修斯", "zh"), ("", "en")])
def test_language_of(text, language):
    assert language_of(text) == language


def test_ollama_brain_against_a_fake_server():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    asked = []

    class FakeOllama(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(body)
            reply = json.dumps({"message": {"content": "<think>hmm</think>The wait is ten minutes."}}).encode() + b"\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        brain = stages.OllamaBrain({"model": "m", "url": f"http://127.0.0.1:{server.server_port}/api/chat"})
        assert " ".join(brain.reply("how long is the wait", threading.Event())) == "The wait is ten minutes."
        assert asked[0]["messages"][0]["role"] == "system"
        assert asked[0]["messages"][-1] == {"role": "user", "content": "how long is the wait"}
        assert asked[0]["think"] is False
        brain.forget()
        list(brain.reply("hello", threading.Event()))
        assert len(asked[1]["messages"]) == 2  # system + the new question only
    finally:
        server.shutdown()


@pytest.mark.parametrize("overlay", ["camera.toml", "offline_camera.toml"])
def test_camera_overlays_pick_the_camera(overlay):
    config = config_file.load(HERE / overlay)
    assert config["stages"]["eyes"] == "camera"
    assert 0 < config["eyes"]["camera"]["near_height"] <= 1
