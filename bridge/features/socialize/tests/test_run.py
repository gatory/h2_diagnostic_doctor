"""The driver with fake stages: timing, joining and what it prints."""

import queue
import threading
import time
from types import SimpleNamespace

import pytest

from machine import Allowed, Answer, AnswerStarted, SpokeDone, Stop, Toggle
from run import Speaker, run
from settings import Settings


class Log:
    def __init__(self):
        self.lines = []

    def log(self, stage, name, seconds, **extra):
        self.lines.append((stage, name, seconds))


class Brain:
    def __init__(self, think_s=0.0):
        self.think_s = think_s
        self.asked = []

    def warm_up(self):
        pass

    def forget(self):
        pass

    def reply(self, text, cancelled):
        self.asked.append(text)
        cancelled.wait(self.think_s)
        if not cancelled.is_set():
            yield f"About {text}"


class Voice:
    def __init__(self):
        self.said = []

    def speak(self, sentences, cancelled, before_sound):
        before_sound()
        if not cancelled.is_set():
            self.said += [(sentence, time.monotonic()) for sentence in sentences]


def fake_stages(brain, ears=None, gate=None):
    quiet = SimpleNamespace(start=lambda *a: None)
    return SimpleNamespace(gate=gate or quiet, eyes=quiet, ears=ears or quiet, brain=brain,
                           voices={"en": Voice()}, lights=SimpleNamespace(show=lambda name: None),
                           names={"brain": "fake", "voice_en": "fake"})


def test_a_fast_answer_waits_for_the_person_to_finish():
    stages, events, log = fake_stages(Brain()), queue.Queue(), Log()
    heard_at = time.monotonic()
    Speaker(stages, events, log, patience_s=0.4).start(Answer("hello"), heard_at)
    assert events.get(timeout=2) == AnswerStarted("hello")
    assert events.get(timeout=2) == SpokeDone()
    assert stages.voices["en"].said[0][1] - heard_at >= 0.4
    assert ("reply_delay" in [stage for stage, _, _ in log.lines])


def test_a_slow_answer_waits_no_longer():
    stages, events = fake_stages(Brain(think_s=0.4)), queue.Queue()
    heard_at = time.monotonic()
    Speaker(stages, events, Log(), patience_s=0.4).start(Answer("hello"), heard_at)
    events.get(timeout=2)
    assert time.monotonic() - heard_at < 0.7


@pytest.fixture
def driver(monkeypatch):
    """Runs the driver; returns (say into the ears, ears' log, post an event, stages)."""
    monkeypatch.setattr("run.read_stdin", lambda events: None)
    started = []

    def start(brain):
        wires = SimpleNamespace()
        ears = SimpleNamespace(start=lambda heard, log: wires.__dict__.update(heard=heard, log=log))
        gate = SimpleNamespace(start=lambda emit: wires.__dict__.update(emit=emit))
        stages = fake_stages(brain, ears, gate)
        thread = threading.Thread(target=run, args=(stages, Settings(patience_s=0.0), Log()), daemon=True)
        thread.start()
        while not hasattr(wires, "emit"):
            time.sleep(0.01)
        started.append((wires, thread))
        return wires, stages

    yield start
    for wires, thread in started:
        wires.emit(Stop())
        thread.join(3)


def test_two_parts_are_answered_together(driver):
    wires, stages = driver(Brain(think_s=0.3))
    wires.emit(Allowed())
    wires.heard("I have an appointment")
    time.sleep(0.1)
    wires.heard("at four")
    time.sleep(0.6)
    assert [text for text, _ in stages.voices["en"].said] == ["About I have an appointment at four"]


def test_while_off_nothing_people_say_is_shown(driver, capsys):
    wires, _ = driver(Brain())
    wires.heard("private talk")
    wires.log("ignored: more private talk")
    time.sleep(0.1)
    assert "private" not in capsys.readouterr().out
    wires.emit(Toggle())
    wires.heard("hello robot")
    time.sleep(0.2)
    assert "heard: hello robot" in capsys.readouterr().out
