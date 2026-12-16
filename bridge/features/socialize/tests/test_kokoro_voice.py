"""The Kokoro voice with a fake model and a fake speaker."""

import threading
import time

import numpy as np
import pytest

import kokoro_voice
from kokoro_voice import PLAY_RATE, KokoroVoice, to_pcm
from language import split_sentences
from robot import H2Audio
from stages import UnitreeAsrEars


class FakeModel:
    seconds = 0.2

    def __init__(self):
        self.said = []

    def get_voices(self):
        return ["bm_lewis", "af_kore"]

    def create(self, text, voice, speed, lang):
        self.said.append((text, lang))
        if "broken" in text:
            raise ValueError("no phonemes")
        return np.zeros(int(24000 * self.seconds), dtype=np.float32), 24000


class FakeRobot:
    def __init__(self):
        self.streaming = threading.Event()
        self.stopped_at = 0.0
        self.played = []
        self.stops = 0

    def play(self, stream_id, pcm):
        assert self.streaming.is_set()
        self.played.append((stream_id, len(pcm) / (PLAY_RATE * 2)))
        return 0

    def stop_playing(self):
        self.stops += 1


@pytest.fixture
def robot():
    return FakeRobot()


@pytest.fixture
def voice(monkeypatch, robot):
    model = FakeModel()
    monkeypatch.setattr(kokoro_voice, "load_model", lambda folder: model)
    voice = KokoroVoice({"voice": "bm_lewis"}, lambda: robot, "en")
    model.said.clear()
    return voice


def test_sentences_play_in_order_as_one_stream(voice, robot):
    before = []
    voice.speak(["Hello there. How are you?"], threading.Event(), lambda: before.append(len(robot.played)))
    assert voice.model.said == [("Hello there.", "en-gb"), ("How are you?", "en-gb")]
    assert len({stream_id for stream_id, _ in robot.played}) == 1
    assert before == [0]  # once, with nothing played yet
    assert robot.stops == 1 and not robot.streaming.is_set()
    assert robot.stopped_at > 0


def test_speak_blocks_until_the_sound_is_over(voice, robot):
    started = time.monotonic()
    voice.speak(["One sentence."], threading.Event(), lambda: None)
    assert time.monotonic() - started >= sum(seconds for _, seconds in robot.played)


def test_cut_off_stops_the_robot_without_sending_the_rest(voice, robot):
    voice.model.seconds = 10
    cancelled = threading.Event()
    threading.Timer(0.3, cancelled.set).start()
    started = time.monotonic()
    voice.speak(["A very long sentence."], cancelled, lambda: None)
    assert time.monotonic() - started < 1
    assert sum(seconds for _, seconds in robot.played) <= 2
    assert robot.stops == 1 and not robot.streaming.is_set()


def test_a_synthesis_error_reaches_the_driver(voice, robot):
    with pytest.raises(ValueError, match="no phonemes"):
        voice.speak(["This is broken."], threading.Event(), lambda: None)
    assert robot.played == []


def test_nothing_to_say(voice, robot):
    voice.speak(["..."], threading.Event(), pytest.fail)
    assert robot.played == [] and robot.stops == 0


def test_the_first_sentence_plays_before_the_second_is_written(voice, robot):
    def written():
        yield "First."
        deadline = time.monotonic() + 2
        while not robot.played and time.monotonic() < deadline:
            time.sleep(0.01)
        played_meanwhile.append(len(robot.played))
        yield "Second."

    played_meanwhile = []
    voice.speak(written(), threading.Event(), lambda: None)
    assert played_meanwhile[0] >= 1
    assert [text for text, _ in voice.model.said] == ["First.", "Second."]


def test_cut_off_right_before_the_sound_plays_nothing(voice, robot):
    cancelled = threading.Event()
    voice.speak(["Hello."], cancelled, cancelled.set)
    assert robot.played == [] and robot.stops == 0


def test_unknown_voice_lists_the_known_ones(monkeypatch, robot):
    monkeypatch.setattr(kokoro_voice, "load_model", lambda folder: FakeModel())
    with pytest.raises(ValueError, match="known: bm_lewis, af_kore"):
        KokoroVoice({"voice": "bm_jarvis"}, lambda: robot, "en")


def test_missing_model_says_how_to_get_it(tmp_path):
    pytest.importorskip("kokoro_onnx")
    with pytest.raises(RuntimeError, match="get_models.sh"):
        kokoro_voice.load_model(tmp_path)


def test_split_sentences():
    assert split_sentences("Hi!  I'm Perseus. Ready? ... ") == ["Hi!", "I'm Perseus.", "Ready?"]
    assert split_sentences("no full stop") == ["no full stop"]
    assert split_sentences("Dr. Lee charges 3.5 times. Why?") == ["Dr. Lee charges 3.5 times.", "Why?"]
    assert split_sentences("你好！我们九点开门。") == ["你好！", "我们九点开门。"]


def tone(hz, level=0.5):
    return level * np.sin(2 * np.pi * hz * np.arange(24000) / 24000)


def level_of(pcm):
    samples = np.frombuffer(pcm, dtype="<i2")[1000:-1000] / 32767
    return np.sqrt((samples ** 2).mean()) * np.sqrt(2)


def test_to_pcm_keeps_speech_and_drops_what_16_khz_cannot_hold():
    assert len(to_pcm(tone(440), 24000)) == PLAY_RATE * 2
    assert level_of(to_pcm(tone(440), 24000)) == pytest.approx(0.5, abs=0.01)
    assert level_of(to_pcm(tone(10000), 24000)) < 0.01


def test_to_pcm_turns_down_instead_of_clipping():
    assert level_of(to_pcm(tone(440, level=1.5), 24000)) == pytest.approx(1.0, abs=0.01)


def test_the_robot_ignores_its_own_streamed_voice():
    audio = H2Audio.__new__(H2Audio)
    audio.speaking, audio.streaming, audio.stopped_at = threading.Event(), threading.Event(), 0.0
    audio._text_listeners = []
    heard, ignored = [], []
    UnitreeAsrEars({"echo_guard_s": 1.0}, lambda: audio).start(heard.append, ignored.append)
    say = audio._text_listeners[0]
    audio.streaming.set()
    say(100.0, "my own words", "en")
    audio.streaming.clear()
    audio.stopped_at = 101.0
    say(101.5, "the echo", "en")
    say(103.0, "a person", "en")
    assert heard == ["a person"]
    assert len(ignored) == 2
