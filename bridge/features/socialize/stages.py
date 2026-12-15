"""Every stage implementation and the registries that name them. config.toml picks by name.

A stage is any object with the stage's methods (no base class):
- gate:   start(emit)                 emit(Allowed() / NotAllowed() / Toggle()) to turn the mode on or off
- ears:   start(heard)                heard(text) for every usable utterance
- brain:  reply(text) -> str, forget()
- voice:  speak(text, cancelled)      blocks until said or `cancelled` is set
- lights: show(name)                  name = a state, or "thinking" / "speaking"
A factory takes (options, robot) and returns the stage; `options` is the stage's own table in config.toml
(e.g. [brain.ollama]), `robot()` opens the shared H2Audio on first use. Voices also get their language.
"""

import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

from h2_bridge.robot.remote import BUTTONS
from language import count_letters
from machine import Allowed, Toggle
from remote_toggle import ComboPress
from robot import CUT_OFFS

HERE = Path(__file__).resolve().parent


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
            if self.robot.speaking.is_set() or at - self.robot.stopped_at < self.echo_guard_s:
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


class OllamaBrain:
    """A local model served by Ollama. From voice/chat.py's LocalBrain."""

    def __init__(self, options: dict):
        self.model = options["model"]
        self.url = options.get("url", "http://127.0.0.1:11434/api/chat")
        self.temperature = options.get("temperature", 1.0)
        self.keep_messages = options.get("keep_messages", 20)
        self.system = (HERE / options.get("prompt_file", "prompt.txt")).read_text()
        self.messages: list[dict] = []
        # Thinking models (qwen3) would reason before every reply: too slow for speech. Models without
        # thinking reject the field; then we stop sending it.
        self.think_off = True

    def forget(self) -> None:
        self.messages = []

    def _post(self) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": self.system}] + self.messages[-self.keep_messages:],
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_ctx": 4096, "temperature": self.temperature},
        }
        if self.think_off:
            body["think"] = False
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)

    def reply(self, text: str) -> str:
        self.messages.append({"role": "user", "content": text})
        try:
            try:
                data = self._post()
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")
                if not (self.think_off and "think" in detail.lower()):
                    raise urllib.error.HTTPError(e.url, e.code, detail, e.headers, None)
                self.think_off = False
                data = self._post()
        except urllib.error.HTTPError as e:
            self.messages.pop()
            print(f"  (Ollama error {e.code}: {str(e.msg)[:200]})")
            return "Sorry, something went wrong on my side."
        except (urllib.error.URLError, TimeoutError) as e:
            self.messages.pop()
            print(f"  (can't reach Ollama at {self.url}: {e}; is it running? `ollama serve`)")
            return "My brain isn't running."

        answer = data.get("message", {}).get("content", "")
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
        if not answer:
            self.messages.pop()
            return "Sorry, I lost my train of thought."
        self.messages.append({"role": "assistant", "content": answer})
        return answer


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
EARS = {
    "typed": lambda options, robot: TypedEars(),
    "unitree_asr": UnitreeAsrEars,
}
BRAINS = {
    "echo": lambda options, robot: EchoBrain(),
    "ollama": lambda options, robot: OllamaBrain(options),
}
VOICES = {
    "print": lambda options, robot, language: PrintVoice(),
    "tts_maker": TtsMakerVoice,
}
LIGHTS = {
    "print": lambda options, robot: PrintLights(),
    "led": LedLights,
}
