"""Socialize mode: the state machine driven by the stages config.toml picks. Talks only, never moves the robot.

    uv run python features/socialize/run.py                              # on the robot (config.toml)
    uv run python features/socialize/run.py --config features/socialize/offline.toml   # no robot, no model

Typed text always counts as heard. Commands:
    /seen /lost      a person appears / leaves (the camera eyes do this by themselves)
    /toggle          turn the mode on / off, like the button combo on the remote
    /allow /deny     turn it on / off
    /quit            stop (Ctrl-C does the same)
Every stage's time goes to bridge/outputs/socialize/<date>/timings_<time>.jsonl, under the name config.toml gave it.
"""

import argparse
import json
import queue
import sys
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from itertools import chain
from pathlib import Path

import config as config_file
from language import language_of
from machine import (Allowed, Answer, AnswerStarted, Forget, Heard, Light, Mode, NotAllowed, PersonLost, PersonSeen,
                     Quit, Say, SpokeDone, Stop, StopSpeaking, Tick, Toggle, step)

TICK_S = 0.25
LAST_CUT_OFF_S = 6.0  # on quitting, time for the speaker thread to silence the robot
COMMANDS = {"/seen": PersonSeen, "/lost": PersonLost, "/toggle": Toggle, "/allow": Allowed,
            "/deny": NotAllowed, "/quit": Stop}
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "outputs" / "socialize"


class Timings:
    """One JSON line per measured stage, also printed."""

    def __init__(self, names: dict[str, str]):
        now = datetime.now()
        folder = OUTPUT_DIR / now.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"timings_{now.strftime('%H%M%S')}.jsonl"
        self._file = self.path.open("x")
        self._lock = threading.Lock()
        self.log("config", "-", 0.0, stages=names)

    def log(self, stage: str, name: str, seconds: float, **extra) -> None:
        if stage != "config":
            print(f"  ({stage} {name}: {seconds:.2f} s)")
        line = {"t": round(time.time(), 3), "stage": stage, "name": name, "s": round(seconds, 3)} | extra
        with self._lock:
            self._file.write(json.dumps(line, ensure_ascii=False) + "\n")
            self._file.flush()

    def close(self) -> None:
        self._file.close()


class Speaker:
    """Runs Say / Answer one at a time in its own thread (brain, then voice), so the main loop never blocks
    and a cut-off can stop it. Puts SpokeDone on the event queue when a job finishes uncut."""

    def __init__(self, stages, events: queue.Queue, timings: Timings, patience_s: float):
        self.patience_s = patience_s
        self.stages = stages
        self.events = events
        self.timings = timings
        self.jobs: queue.Queue = queue.Queue()
        self.cancelled = threading.Event()
        self._thread = threading.Thread(target=self._work, daemon=True, name="speaker")
        self._thread.start()

    def start(self, job: Say | Answer, heard_at: float | None) -> None:
        self.cancelled = threading.Event()
        self.jobs.put((job, heard_at, self.cancelled))

    def cut_off(self) -> None:
        self.cancelled.set()
        while not self.jobs.empty():
            self.jobs.get_nowait()

    def close(self) -> None:
        """Cut off and let the thread finish, or the program would exit before the stop call is sent."""
        self.cut_off()
        self.jobs.put(None)
        self._thread.join(LAST_CUT_OFF_S)

    def _work(self) -> None:
        while (entry := self.jobs.get()) is not None:
            job, heard_at, cancelled = entry
            try:
                self._run(job, heard_at, cancelled)
            except Exception as e:  # a failing stage must not kill the mode silently
                print(f"  (speaker failed: {type(e).__name__}: {e})")
                if not cancelled.is_set():
                    self.events.put(SpokeDone())

    def _run(self, job: Say | Answer, heard_at: float | None, cancelled: threading.Event) -> None:
        if isinstance(job, Answer):
            self.stages.lights.show("thinking")
            sentences = self._think(job.heard, cancelled)
        else:
            sentences = iter([job.text])
        first = next(sentences, None)
        if first is None or cancelled.is_set():
            return
        language = language_of(first)
        if language not in self.stages.voices:
            language = "en"
        name = self.stages.names[f"voice_{language}"]

        def before_sound() -> None:
            if heard_at is not None:
                cancelled.wait(max(0.0, heard_at + self.patience_s - time.monotonic()))
            if cancelled.is_set():
                return
            if isinstance(job, Answer):
                self.events.put(AnswerStarted(job.heard))
                self.timings.log("reply_delay", name, time.monotonic() - heard_at)
            self.stages.lights.show("speaking")

        started = time.monotonic()
        self.stages.voices[language].speak(chain([first], sentences), cancelled, before_sound)
        self.timings.log("voice", name, time.monotonic() - started, language=language, cut_off=cancelled.is_set())
        if not cancelled.is_set():
            self.events.put(SpokeDone())

    def _think(self, question: str, cancelled: threading.Event) -> Iterator[str]:
        """The brain's sentences, timed: `s` for the whole answer, `first_sentence_s` for what the person waits for."""
        started = time.monotonic()
        sentences = []
        first_sentence_s = None
        for sentence in self.stages.brain.reply(question, cancelled):
            if first_sentence_s is None:
                first_sentence_s = round(time.monotonic() - started, 3)
            sentences.append(sentence)
            yield sentence
        if not cancelled.is_set():
            self.timings.log("brain", self.stages.names["brain"], time.monotonic() - started,
                             first_sentence_s=first_sentence_s, heard=question, reply=" ".join(sentences))


def read_stdin(events: queue.Queue) -> None:
    for line in sys.stdin:
        line = line.strip()
        if line.startswith("/"):
            command = COMMANDS.get(line)
            if command is None:
                print(f"  unknown command {line!r}; known: {' '.join(COMMANDS)}")
            else:
                events.put(command())
        elif line:
            events.put(Heard(line))
    events.put(Stop())


def run(stages, settings, timings: Timings) -> None:
    events: queue.Queue = queue.Queue()
    speaker = Speaker(stages, events, timings, settings.patience_s)

    mode = Mode()

    def log_while_on(text: str) -> None:
        """While off, nothing people say nearby is shown."""
        if mode.state != "off":
            print(text)

    threading.Thread(target=stages.brain.warm_up, daemon=True, name="warm-up").start()
    threading.Thread(target=read_stdin, args=(events,), daemon=True, name="stdin").start()
    stages.ears.start(lambda text: events.put(Heard(text)), log_while_on)
    stages.gate.start(events.put)
    stages.eyes.start(events.put)

    stages.lights.show(mode.state)
    last_heard_at = None
    try:
        while not mode.stopped:
            try:
                event = events.get(timeout=TICK_S)
            except queue.Empty:
                event = Tick()
            now = time.monotonic()
            if isinstance(event, Heard):
                last_heard_at = now
                log_while_on(f"heard: {event.text}")
            before = mode.state
            result = step(mode, event, now, settings)
            mode = result.mode
            unheard = isinstance(event, Heard) and before == "off"
            if (not isinstance(event, Tick | AnswerStarted) or result.actions) and not unheard:
                change = f"{before} -> {mode.state}" if mode.state != before else mode.state
                print(f"[{type(event).__name__}] {change}")
            carry_out(result.actions, stages, speaker, last_heard_at)
            if isinstance(event, SpokeDone) and mode.state == before:
                stages.lights.show(mode.state)  # back from "speaking" to the state's own light
    except KeyboardInterrupt:
        carry_out(step(mode, Stop(), time.monotonic(), settings).actions, stages, speaker, None)
    finally:
        speaker.close()


def carry_out(actions, stages, speaker: Speaker, heard_at: float | None) -> None:
    for action in actions:
        match action:
            case Say():
                speaker.start(action, None)
            case Answer():
                speaker.start(action, heard_at)
            case StopSpeaking():
                speaker.cut_off()
            case Light(state):
                stages.lights.show(state)
            case Forget():
                stages.brain.forget()
            case Quit():
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, metavar="FILE", help="a file laid over config.toml, e.g. offline.toml")
    args = parser.parse_args()

    config = config_file.load(args.config)
    settings = config_file.settings_from(config)
    opened = {}

    def robot():
        if "audio" not in opened:
            from robot import H2Audio

            opened["audio"] = H2Audio(config["robot"]["interface"])
        return opened["audio"]

    try:
        stages = config_file.build_stages(config, robot)
    except (ValueError, RuntimeError) as e:
        sys.exit(f"can't start: {e}")
    timings = Timings(stages.names)
    print(__doc__.split("\n\n", 1)[1])
    print("stages: " + ", ".join(f"{k}={v}" for k, v in stages.names.items()))
    print(f"timings: {timings.path}\n")
    try:
        run(stages, settings, timings)
    finally:
        stages.lights.show("off")
        timings.close()


if __name__ == "__main__":
    main()
