"""Every stage implementation and the registries that name them. config.toml picks by name.

A stage is any object with the stage's methods (no base class):
- gate:   start(emit)                 emit(Allowed() / NotAllowed() / Toggle()) to turn the mode on or off
- eyes:   start(emit)                 emit(PersonSeen() / PersonLost()) when someone arrives / leaves
- ears:   start(heard, log)           heard(text) for every usable utterance, log(text) for ignored ones
- brain:  reply(text, cancelled)      yields the answer sentence by sentence
          forget(), warm_up()         warm_up may take long; called once, in its own thread
- voice:  speak(sentences, cancelled, before_sound)
                                      blocks until said or `cancelled` is set; `sentences` may still be
                                      being written; calls before_sound() once, right before the first sound
- lights: show(name)                  name = a state, or "thinking" / "speaking"
A factory takes (options, robot) and returns the stage; `options` is the stage's own table in config.toml
(e.g. [brain.ollama]), `robot()` opens the shared H2Audio on first use. Voices also get their language.
"""

import http.client
import io
import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from h2_bridge.robot.remote import BUTTONS
from kokoro_voice import KokoroVoice
from language import count_letters, split_sentences, take_sentences
from machine import Allowed, Toggle
from person_camera import CameraEyes
from remote_toggle import ComboPress
from robot import CUT_OFFS

HERE = Path(__file__).resolve().parent
MODEL_TIMEOUT_S = 120


# gates

class AlwaysGate:
    def start(self, emit) -> None:
        emit(Allowed())


class RemoteGate:
    """Off at start; a button combo on the robot's remote turns the mode on and off, in any FSM state."""

    def __init__(self, options: dict, robot):
        self.buttons = options["buttons"]
        unknown = set(self.buttons) - set(BUTTONS)
        if unknown or not self.buttons:
            raise ValueError(f"bad [gate.remote] buttons {self.buttons}; known: {', '.join(BUTTONS)}")
        self.robot = robot()

    def start(self, emit) -> None:
        combo = ComboPress(self.buttons)

        def on_buttons(held: tuple[str, ...]) -> None:
            if combo.pressed(held):
                emit(Toggle())

        self.robot.on_buttons(on_buttons)
        print(f"off; press {' + '.join(self.buttons)} on the remote to turn socialize mode on or off")


# eyes

class TypedEyes:
    """Nothing extra: the driver already takes /seen and /lost."""

    def start(self, emit) -> None:
        pass


# ears

class TypedEars:
    """Nothing extra: the driver already treats typed text as heard."""

    def start(self, heard, log) -> None:
        pass


class UnitreeAsrEars:
    """Unitree's speech recognition on rt/audio_msg (the mic must be on: wake-up mode, see docs/voice.md)."""

    def __init__(self, options: dict, robot):
        self.robot = robot()
        self.echo_guard_s = options.get("echo_guard_s", 1.0)
        self.min_letters = options.get("min_letters", 2)

    def start(self, heard, log) -> None:
        def on_text(at: float, text: str, language: str) -> None:
            if self.robot.is_own_voice(at, self.echo_guard_s):
                log(f"  (ignored while/just after speaking: {text!r})")
            elif sum(count_letters(text)) < self.min_letters:
                log(f"  (ignored as noise [{language}]: {text!r})")
            else:
                heard(text)

        self.robot.on_text(on_text)


# brains

class EchoBrain:
    def warm_up(self) -> None:
        pass

    def reply(self, text: str, cancelled: threading.Event) -> Iterator[str]:
        yield f"You said: {text}"

    def forget(self) -> None:
        pass


class ChatBrain:
    """The conversation and its error replies, shared by the model servers. A subclass sends it: _stream(messages)."""

    default_url = ""
    start_hint = ""

    def __init__(self, options: dict):
        self.model = options.get("model")
        self.url = options.get("url", self.default_url)
        self.temperature = options.get("temperature", 1.0)
        self.keep_messages = options.get("keep_messages", 20)
        self.system = (HERE / options.get("prompt_file", "prompt.txt")).read_text()
        self.messages: list[dict] = []

    def _stream(self, messages: list[dict]) -> Iterator[str]:
        """The model's answer, in pieces as it writes them."""
        raise NotImplementedError

    def warm_up(self) -> None:
        pass

    def forget(self) -> None:
        self.messages = []

    def reply(self, text: str, cancelled: threading.Event) -> Iterator[str]:
        """The answer sentence by sentence. Only a complete, uncancelled answer is remembered."""
        # forget() may swap self.messages from another thread while the model answers: a late answer then
        # goes to the old conversation, not the next person's.
        conversation = self.messages
        question = {"role": "user", "content": text}
        spoken: list[str] = []
        try:
            for sentence in self._sentences([*conversation, question], cancelled):
                spoken.append(sentence)
                yield sentence
        except urllib.error.HTTPError as e:
            print(f"  (model server error {e.code}: {e.read().decode(errors='replace')[:200]})")
            yield "Sorry, something went wrong on my side."
            return
        except (OSError, http.client.HTTPException) as e:
            print(f"  (can't reach the model at {self.url}: {e}; is it running? {self.start_hint})")
            if not spoken:
                yield "My brain isn't running."
            return
        if cancelled.is_set():
            return
        if not spoken:
            yield "Sorry, I lost my train of thought."
            return
        conversation += [question, {"role": "assistant", "content": " ".join(spoken)}]

    def _sentences(self, conversation: list[dict], cancelled: threading.Event) -> Iterator[str]:
        unfinished = ""
        for piece in self._stream([{"role": "system", "content": self.system}] + self._recent(conversation)):
            if cancelled.is_set():
                return
            unfinished = re.sub(r"<think>.*?</think>", "", unfinished + piece, flags=re.DOTALL)
            if "<think>" not in unfinished:
                finished, unfinished = take_sentences(unfinished)
                yield from finished
        if "<think>" not in unfinished:
            yield from split_sentences(unfinished)

    def _recent(self, conversation: list[dict]) -> list[dict]:
        recent = conversation[-self.keep_messages:]
        # Some models' chat templates refuse a conversation that opens with the assistant.
        return recent[1:] if recent[0]["role"] == "assistant" else recent


def open_json(url: str, body: dict | None = None):
    """POST `body`, or GET without one; the open response."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(request, timeout=MODEL_TIMEOUT_S)


class OllamaBrain(ChatBrain):
    """A local model served by Ollama. From voice/chat.py's LocalBrain."""

    default_url = "http://127.0.0.1:11434/api/chat"
    start_hint = "`ollama serve`"

    def __init__(self, options: dict):
        super().__init__(options)
        self.keep_alive = options.get("keep_alive", "4h")
        # Thinking models (qwen3) would reason before every reply: too slow for speech. Models without
        # thinking reject the field; then we stop sending it.
        self.think_off = True

    def warm_up(self) -> None:
        """Load the model and have it read the system prompt, so the first reply isn't slower than the rest."""
        started = time.monotonic()
        try:
            for _ in self._stream([{"role": "system", "content": self.system}, {"role": "user", "content": "Hello"}],
                                  num_predict=1):
                pass
        except (OSError, http.client.HTTPException) as e:
            print(f"  (the model isn't ready: {e}; {self.start_hint})")
        else:
            print(f"  (the model is ready after {time.monotonic() - started:.1f} s)")

    def _stream(self, messages: list[dict], **options) -> Iterator[str]:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "keep_alive": self.keep_alive,
            "options": {"num_ctx": 4096, "temperature": self.temperature} | options,
        }
        with self._open(body) as response:
            for line in response:
                data = json.loads(line)
                if "error" in data:
                    raise ConnectionError(data["error"])
                yield data.get("message", {}).get("content") or ""

    def _open(self, body: dict):
        if self.think_off:
            try:
                return open_json(self.url, body | {"think": False})
            except urllib.error.HTTPError as e:
                detail = e.read()
                if b"think" not in detail.lower():
                    raise urllib.error.HTTPError(e.url, e.code, e.msg, e.headers, io.BytesIO(detail)) from None
                self.think_off = False
        return open_json(self.url, body)


class VllmBrain(ChatBrain):
    """A local model served by vLLM (OpenAI-style API). Without a `model` option it uses the one being served."""

    default_url = "http://127.0.0.1:8000/v1"
    start_hint = "`vllm serve <model>`"

    def __init__(self, options: dict):
        super().__init__(options)
        self.max_tokens = options.get("max_tokens", 300)

    def _stream(self, messages: list[dict]) -> Iterator[str]:
        if self.model is None:
            with open_json(f"{self.url}/models") as response:
                self.model = json.load(response)["data"][0]["id"]
            print(f"  (vLLM serves {self.model})")
        with open_json(f"{self.url}/chat/completions", {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},  # qwen3 thinks first otherwise: too slow for speech
        }) as response:
            for line in response:
                if not line.startswith(b"data:") or line.strip() == b"data: [DONE]":
                    continue
                data = json.loads(line[len(b"data:"):])
                if "error" in data:
                    raise ConnectionError(data["error"])
                for choice in data.get("choices", []):
                    yield choice["delta"].get("content") or ""


# voices

class PrintVoice:
    """Prints instead of speaking, taking about as long as speech would (so timeouts behave)."""

    WORDS_PER_S = 2.5

    def speak(self, sentences: Iterable[str], cancelled: threading.Event, before_sound: Callable[[], None]) -> None:
        started = False
        for sentence in sentences:
            if not started:
                before_sound()
                started = True
            if cancelled.is_set():
                return
            print(f"  ROBOT SAYS: {sentence}")
            cancelled.wait(0.5 + len(sentence.split()) / self.WORDS_PER_S)


class TtsMakerVoice:
    """Unitree's TTS on the robot. It has no stop call of its own: `cut_off` names the way to try (robot.CUT_OFFS)."""

    def __init__(self, options: dict, robot, language: str):
        self.cut_off = options.get("cut_off", "play_stop")
        if self.cut_off not in CUT_OFFS:
            raise ValueError(f"unknown cut_off {self.cut_off!r} in [voice.tts_maker]; known: {', '.join(CUT_OFFS)}")
        self.robot = robot()
        self.speaker_id = options.get("speaker_ids", {}).get(language, 1)

    def speak(self, sentences: Iterable[str], cancelled: threading.Event, before_sound: Callable[[], None]) -> None:
        text = " ".join(sentences)  # one call for the whole text: separate calls would leave gaps
        if not text or cancelled.is_set():
            return
        before_sound()
        if cancelled.is_set():
            return
        code = self.robot.tts(text, self.speaker_id)
        if code != 0:
            print(f"  (TtsMaker error {code})")
            return
        self.robot.wait_spoken(text, cancelled)
        if cancelled.is_set():
            quiet = self.robot.cut_off(self.cut_off)
            print(f"  (cut-off {self.cut_off}: {'quiet' if quiet else 'still talking'})")


# lights

class PrintLights:
    def show(self, name: str) -> None:
        print(f"  [light: {name}]")


class LedLights:
    def __init__(self, options: dict, robot):
        self.robot = robot()
        self.colours = {name: tuple(rgb) for name, rgb in options.items()}

    def show(self, name: str) -> None:
        if name in self.colours:
            self.robot.led(self.colours[name])


GATES = {
    "always": lambda options, robot: AlwaysGate(),
    "remote": RemoteGate,
}
EYES = {
    "typed": lambda options, robot: TypedEyes(),
    "camera": CameraEyes,
}
EARS = {
    "typed": lambda options, robot: TypedEars(),
    "unitree_asr": UnitreeAsrEars,
}
BRAINS = {
    "echo": lambda options, robot: EchoBrain(),
    "ollama": lambda options, robot: OllamaBrain(options),
    "vllm": lambda options, robot: VllmBrain(options),
}
VOICES = {
    "print": lambda options, robot, language: PrintVoice(),
    "tts_maker": TtsMakerVoice,
    "kokoro": KokoroVoice,
}
LIGHTS = {
    "print": lambda options, robot: PrintLights(),
    "led": LedLights,
}
