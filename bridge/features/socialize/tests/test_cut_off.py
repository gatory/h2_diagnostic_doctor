"""Cutting the robot's voice off, against a fake voice service."""

import queue
import threading
import time
from types import SimpleNamespace

import pytest

import robot
from machine import Say
from robot import H2Audio
from run import Speaker
from stages import TtsMakerVoice


class FakeClient:
    """Speaks from shortly after TtsMaker until a stop call (if it obeys)."""

    def __init__(self, audio, obeys=True):
        self.audio, self.obeys, self.calls = audio, obeys, []

    def _Call(self, api, parameter):
        if api == "tts":
            self.calls.append("tts")
            threading.Timer(0.1, self.audio.speaking.set).start()
        else:
            self._stop("play_stop")
        return 0, None

    def PlayStream(self, app_name, stream_id, pcm):
        self._stop("silence")
        return 0, None

    def _stop(self, name):
        self.calls.append((name, self.audio.speaking.is_set()))
        if self.obeys:
            self.audio.speaking.clear()


@pytest.fixture
def audio(monkeypatch):
    monkeypatch.setattr(robot, "GOES_QUIET_S", 0.2)
    audio = H2Audio.__new__(H2Audio)  # no DDS
    audio.speaking = threading.Event()
    audio.streaming = threading.Event()
    audio.stopped_at = 0.0
    audio._tts_api, audio._stop_play_api, audio._tts_index = "tts", "stop", 0
    audio.client = FakeClient(audio)
    return audio


@pytest.mark.parametrize("method", ["play_stop", "silence"])
def test_cut_off_mid_sentence(audio, method):
    cancelled = threading.Event()
    threading.Timer(0.3, cancelled.set).start()
    TtsMakerVoice({"cut_off": method}, lambda: audio, "en").speak(["a long sentence " * 10], cancelled, lambda: None)
    assert audio.client.calls == ["tts", (method, True)]
    assert not audio.speaking.is_set()


def test_cut_off_before_the_sound_starts_waits_for_it(audio):
    cancelled = threading.Event()
    threading.Timer(0.03, cancelled.set).start()  # TtsMaker has the text, the sound starts at 0.1 s
    TtsMakerVoice({}, lambda: audio, "en").speak(["hello"], cancelled, lambda: None)
    assert audio.client.calls == ["tts", ("play_stop", True)]


def test_cut_off_before_anything_was_sent_stays_silent(audio):
    cancelled = threading.Event()
    TtsMakerVoice({}, lambda: audio, "en").speak(["hello"], cancelled, cancelled.set)
    assert audio.client.calls == []


def test_a_finished_sentence_gets_no_stop_call(audio):
    threading.Timer(0.3, audio.speaking.clear).start()
    TtsMakerVoice({}, lambda: audio, "en").speak(["hello"], threading.Event(), lambda: None)
    assert audio.client.calls == ["tts"]


def test_still_talking_is_reported(audio, capsys):
    audio.client.obeys = False
    audio.speaking.set()
    assert audio.cut_off("play_stop") is False


def test_unknown_method_is_refused():
    with pytest.raises(ValueError, match="known: play_stop, silence"):
        TtsMakerVoice({"cut_off": "shout"}, lambda: None, "en")


def test_quitting_mid_sentence_silences_the_robot_first(audio):
    stages = SimpleNamespace(names={"brain": "echo", "voice_en": "tts_maker"},
                             voices={"en": TtsMakerVoice({}, lambda: audio, "en")},
                             lights=SimpleNamespace(show=lambda name: None))
    speaker = Speaker(stages, queue.Queue(), SimpleNamespace(log=lambda *a, **k: None), patience_s=0)
    speaker.start(Say("a long sentence " * 10), None)
    time.sleep(0.3)
    speaker.close()
    assert audio.client.calls == ["tts", ("play_stop", True)]
