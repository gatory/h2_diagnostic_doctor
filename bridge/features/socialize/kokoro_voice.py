"""Our own voice: Kokoro (a small local speech model) played through the robot's speaker, or this computer's.

Speaks sentence by sentence: the next one is made while the last one plays, so a long reply starts as soon as
its first sentence is ready. Sound is sent just ahead of playback, so a cut-off leaves little to finish.
Setup: features/socialize/README.md, "Kokoro".
"""

import queue
import subprocess
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np

from language import split_sentences

HERE = Path(__file__).resolve().parent
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
KOKORO_LANGUAGES = {"a": "en-us", "b": "en-gb"}  # by the voice name's first letter: bm_lewis = British male

PLAY_RATE = 16000  # what PlayStream expects, mono 16-bit
CHUNK_BYTES = PLAY_RATE * 2  # 1 s
SEND_AHEAD_S = 0.5
PLAY_OUT_S = 0.3  # the speaker runs a little behind our clock
SENTENCE_PAUSE_S = 0.25


class RobotSpeaker:
    def __init__(self, robot):
        self.robot = robot

    def start(self) -> None:
        self.stream_id = str(time.monotonic_ns())
        self.robot.streaming.set()

    def write(self, pcm: bytes) -> None:
        code = self.robot.play(self.stream_id, pcm)
        if code != 0:
            raise RuntimeError(f"PlayStream error {code}")

    def stop(self) -> None:
        self.robot.stop_playing()
        self.robot.stopped_at = time.monotonic()
        self.robot.streaming.clear()


class ComputerSpeaker:
    """For trying a voice without the robot."""

    def start(self) -> None:
        self.player = subprocess.Popen(
            ["paplay", "--raw", "--format=s16le", "--channels=1", f"--rate={PLAY_RATE}", "--latency-msec=100"],
            stdin=subprocess.PIPE)

    def write(self, pcm: bytes) -> None:
        self.player.stdin.write(pcm)
        self.player.stdin.flush()

    def stop(self) -> None:
        self.player.kill()
        self.player.wait()


class KokoroVoice:
    def __init__(self, options: dict, robot, language: str):
        self.voice = options["voice"]
        self.speed = options.get("speed", 1.0)
        output = options.get("speaker", "robot")
        if output not in ("robot", "computer"):
            raise ValueError(f"unknown speaker {output!r} in [voice.kokoro]; known: robot, computer")
        self.model = load_model(HERE / options.get("model_dir", "models"))
        if self.voice not in self.model.get_voices():
            raise ValueError(f"unknown Kokoro voice {self.voice!r}; known: {', '.join(self.model.get_voices())}")
        self._synthesize("Ready.")  # the first run is slower
        self.speaker = ComputerSpeaker() if output == "computer" else RobotSpeaker(robot())

    def speak(self, sentences: Iterable[str], cancelled: threading.Event, before_sound: Callable[[], None]) -> None:
        made: queue.Queue = queue.Queue()
        threading.Thread(target=self._make_sound, args=(sentences, made, cancelled), daemon=True,
                         name="kokoro").start()
        started = False
        plays_until = 0.0
        try:
            while (pcm := next_sound(made, cancelled)) is not None:
                for i in range(0, len(pcm), CHUNK_BYTES):
                    if cancelled.wait(max(0.0, plays_until - SEND_AHEAD_S - time.monotonic())):
                        return
                    if not started:
                        before_sound()
                        if cancelled.is_set():
                            return
                        self.speaker.start()
                        started = True
                    chunk = pcm[i:i + CHUNK_BYTES]
                    self.speaker.write(chunk)
                    plays_until = max(plays_until, time.monotonic()) + len(chunk) / (PLAY_RATE * 2)
            if started:
                cancelled.wait(max(0.0, plays_until - time.monotonic()) + PLAY_OUT_S)
        finally:
            if started:
                self.speaker.stop()

    def _make_sound(self, sentences: Iterable[str], made: queue.Queue, cancelled: threading.Event) -> None:
        try:
            for text in sentences:
                for sentence in split_sentences(text):
                    if cancelled.is_set():
                        return
                    made.put(self._synthesize(sentence))
            made.put(None)
        except Exception as e:  # handed to speak(), which would otherwise wait forever
            made.put(e)

    def _synthesize(self, sentence: str) -> bytes:
        samples, rate = self.model.create(sentence, voice=self.voice, speed=self.speed,
                                          lang=KOKORO_LANGUAGES.get(self.voice[0], "en-us"))
        return to_pcm(samples, rate) + bytes(int(SENTENCE_PAUSE_S * PLAY_RATE) * 2)


def load_model(folder: Path):
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        raise RuntimeError("Kokoro isn't installed; from bridge/: uv sync --group socialize") from None
    paths = [folder / name for name in MODEL_FILES]
    if not all(path.exists() for path in paths):
        raise RuntimeError(f"no Kokoro model in {folder}; from bridge/: sh features/socialize/get_models.sh")
    return Kokoro(*map(str, paths))


def next_sound(made: queue.Queue, cancelled: threading.Event) -> bytes | None:
    while not cancelled.is_set():
        try:
            item = made.get(timeout=0.05)
        except queue.Empty:
            continue
        if isinstance(item, Exception):
            raise item
        return item
    return None


def to_pcm(samples: np.ndarray, rate: int) -> bytes:
    """Kokoro's 24 kHz floats -> 16 kHz 16-bit, turned down if they would clip."""
    if rate * 2 != PLAY_RATE * 3:
        raise ValueError(f"expected 24000 Hz from Kokoro, got {rate}")
    # 24 -> 48 -> 16 kHz; the low-pass keeps sound above 8 kHz from folding back as hiss.
    taps = np.arange(-48, 49)
    cutoff = 7400 / 48000
    low_pass = 2 * cutoff * np.sinc(2 * cutoff * taps) * np.hamming(len(taps))
    doubled = np.zeros(len(samples) * 2)
    doubled[::2] = samples
    resampled = 2 * np.convolve(doubled, low_pass, mode="same")[::3]
    resampled /= max(1.0, np.abs(resampled).max(initial=0.0))
    return (resampled * 32767).astype("<i2").tobytes()
