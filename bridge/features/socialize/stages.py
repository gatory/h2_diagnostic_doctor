"""Every stage implementation and the registries that name them. config.toml picks by name.

A stage is any object with the stage's methods (no base class):
- gate:   start(emit)                 emit(Allowed() / NotAllowed() / Toggle()) to turn the mode on or off
- eyes:   start(emit)                 emit(PersonSeen() / PersonLost()) when someone arrives / leaves
- ears:   start(heard)                heard(text) for every usable utterance
- brain:  reply(text) -> str, forget()
- voice:  speak(text, cancelled)      blocks until said or `cancelled` is set; returns the seconds until
                                      the first sound, or None if it can't tell
- lights: show(name)                  name = a state, or "thinking" / "speaking"
A factory takes (options, robot) and returns the stage; `options` is the stage's own table in config.toml
(e.g. [brain.ollama]), `robot()` opens the shared H2Audio on first use. Voices also get their language.
"""

import io
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

from h2_bridge.robot.remote import BUTTONS
from kokoro_voice import KokoroVoice
from language import count_letters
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

    def start(self, heard) -> None:
        pass


class UnitreeAsrEars:
    """Unitree's speech recognition on rt/audio_msg (the mic must be on: wake-up mode, see docs/voice.md)."""

    def __init__(self, options: dict, robot):
        self.robot = robot()
        self.echo_guard_s = options.get("echo_guard_s", 1.0)
        self.min_letters = options.get("min_letters", 2)

    def start(self, heard) -> None:
        def on_text(at: float, text: str, language: str) -> None:
            if self.robot.is_own_voice(at, self.echo_guard_s):
                print(f"  (ignored while/just after speaking: {text!r})")
            elif sum(count_letters(text)) < self.min_letters:
                print(f"  (ignored as noise [{language}]: {text!r})")
            else:
                heard(text)

        self.robot.on_text(on_text)


# brains

class EchoBrain:
    def reply(self, text: str) -> str:
        return f"You said: {text}"

    def forget(self) -> None:
        pass


class ChatBrain:
    """The conversation and its error replies, shared by the model servers. A subclass sends it: _ask(messages)."""

    default_url = ""
    start_hint = ""

    def __init__(self, options: dict):
        self.model = options.get("model")
        self.url = options.get("url", self.default_url)
        self.temperature = options.get("temperature", 1.0)
        self.keep_messages = options.get("keep_messages", 20)
        self.system = (HERE / options.get("prompt_file", "prompt.txt")).read_text()
        self.messages: list[dict] = []

    def _ask(self, messages: list[dict]) -> str:
        raise NotImplementedError

    def forget(self) -> None:
        self.messages = []

    def reply(self, text: str) -> str:
        # forget() may swap self.messages from another thread while the model answers: a late answer then
        # goes to the old conversation, not the next person's.
        conversation = self.messages
        conversation.append({"role": "user", "content": text})
        try:
            answer = self._ask([{"role": "system", "content": self.system}] + self._recent(conversation))
        except urllib.error.HTTPError as e:
            conversation.pop()
            print(f"  (model server error {e.code}: {e.read().decode(errors='replace')[:200]})")
            return "Sorry, something went wrong on my side."
        except OSError as e:
            conversation.pop()
            print(f"  (can't reach the model at {self.url}: {e}; is it running? {self.start_hint})")
            return "My brain isn't running."

        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
        if not answer:
            conversation.pop()
            return "Sorry, I lost my train of thought."
        conversation.append({"role": "assistant", "content": answer})
        return answer

    def _recent(self, conversation: list[dict]) -> list[dict]:
        recent = conversation[-self.keep_messages:]
        # Some models' chat templates refuse a conversation that opens with the assistant.
        return recent[1:] if recent[0]["role"] == "assistant" else recent


def fetch_json(url: str, body: dict | None = None) -> dict:
    """POST `body`, or GET without one."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=MODEL_TIMEOUT_S) as response:
        return json.load(response)


class OllamaBrain(ChatBrain):
    """A local model served by Ollama. From voice/chat.py's LocalBrain."""

    default_url = "http://127.0.0.1:11434/api/chat"
    start_hint = "`ollama serve`"

    def __init__(self, options: dict):
        super().__init__(options)
        # Thinking models (qwen3) would reason before every reply: too slow for speech. Models without
        # thinking reject the field; then we stop sending it.
        self.think_off = True

    def _ask(self, messages: list[dict]) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_ctx": 4096, "temperature": self.temperature},
        }
        if self.think_off:
            try:
                return self._content(fetch_json(self.url, body | {"think": False}))
            except urllib.error.HTTPError as e:
                detail = e.read()
                if b"think" not in detail.lower():
                    raise urllib.error.HTTPError(e.url, e.code, e.msg, e.headers, io.BytesIO(detail)) from None
                self.think_off = False
        return self._content(fetch_json(self.url, body))

    @staticmethod
    def _content(data: dict) -> str:
        return data.get("message", {}).get("content") or ""


class VllmBrain(ChatBrain):
    """A local model served by vLLM (OpenAI-style API). Without a `model` option it uses the one being served."""

    default_url = "http://127.0.0.1:8000/v1"
    start_hint = "`vllm serve <model>`"

    def __init__(self, options: dict):
        super().__init__(options)
        self.max_tokens = options.get("max_tokens", 300)

    def _ask(self, messages: list[dict]) -> str:
        if self.model is None:
            self.model = fetch_json(f"{self.url}/models")["data"][0]["id"]
            print(f"  (vLLM serves {self.model})")
        data = fetch_json(f"{self.url}/chat/completions", {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},  # qwen3 thinks first otherwise: too slow for speech
        })
        return data["choices"][0]["message"].get("content") or ""


# voices

class PrintVoice:
    """Prints instead of speaking, taking about as long as speech would (so timeouts behave)."""

    WORDS_PER_S = 2.5

    def speak(self, text: str, cancelled: threading.Event) -> None:
        print(f"  ROBOT SAYS: {text}")
        cancelled.wait(0.5 + len(text.split()) / self.WORDS_PER_S)


class TtsMakerVoice:
    """Unitree's TTS on the robot. It has no stop call of its own: `cut_off` names the way to try (robot.CUT_OFFS)."""

    def __init__(self, options: dict, robot, language: str):
        self.cut_off = options.get("cut_off", "play_stop")
        if self.cut_off not in CUT_OFFS:
            raise ValueError(f"unknown cut_off {self.cut_off!r} in [voice.tts_maker]; known: {', '.join(CUT_OFFS)}")
        self.robot = robot()
        self.speaker_id = options.get("speaker_ids", {}).get(language, 1)

    def speak(self, text: str, cancelled: threading.Event) -> None:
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
