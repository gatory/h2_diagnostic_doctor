#!/usr/bin/env python3
"""Talk with the H2 about what it sees: you speak, it looks through its head camera and answers out loud.

    uv run python look_talk.py eth10                       # speak (voice assistant in wake-up mode, L1+L2)
    uv run python look_talk.py eth10 --type                # type instead of speaking; it still answers aloud
    uv run python look_talk.py eth10 --model gemma3:12b --led
    uv run python look_talk.py --no-robot --image cam0.jpg # no robot: type, answers only printed

    you speak -> Unitree's speech recognition (rt/audio_msg) -> text
              + the newest head-camera frame -> Ollama vision model -> reply
              -> TtsMaker (English or Chinese voice, picked from the reply) -> the robot's speaker

The voice part is the same as features/voice/chat.py (branch test/convo_speech), copied so this
folder runs on its own. The camera and Ollama parts come from look_chat.py next to it.

TALKS ONLY: it never moves the robot. Plays sound, and sets the light strip with --led.
Test script, not part of h2_bridge.
"""

import argparse
import json
import queue
import re
import sys
import threading
import time
import urllib.error

from look_chat import OLLAMA_URL, FixedImage, FrameGrabber, VisionChat

# TtsMaker speaker_id per language. Documented: 0 Chinese, 1 English; 6 picked by ear (2026-12-01).
ENGLISH_VOICE = 6
CHINESE_VOICE = 0

SYSTEM = """You are Perceus, a Unitree H2 humanoid robot, talking with people in a lab.
With every message you get the current picture from your head camera (a wide fisheye lens, so lines
near the edges look curved). When asked what you see, answer from that picture; if you can't tell
from it, say so instead of guessing. For other questions just talk; don't describe the picture unasked.
Everything you write is read aloud by a text-to-speech engine, so:
- Answer in one to three short spoken sentences unless asked for more.
- Plain words only: no markdown, lists, emoji, code, or URLs. Write numbers and units as they're spoken.
- Reply in the language the person used: English, or Mandarin Chinese in simplified characters.
- Never mix languages in one reply (the voice can only speak one): in Chinese replies, write names
  and numbers in Chinese characters too, not in Latin letters or digits.
You can talk and see, but you can't move or act: if asked to, say so briefly.
The input may come from speech recognition and contain mistakes; if it makes no sense, ask them to repeat."""

LED_LISTEN, LED_THINK, LED_SPEAK, LED_OFF = (0, 0, 255), (255, 160, 0), (0, 255, 0), (0, 0, 0)
ECHO_GUARD_S = 1.0  # ignore speech recognised this soon after the robot stops talking (it hears itself)
MIN_LETTERS = 2  # an utterance needs at least this many latin letters or Chinese characters, else it's noise


def is_han(c):
    """A Chinese character (CJK unified ideograph)."""
    return "一" <= c <= "鿿"


def count_letters(text):
    """(latin letters, Chinese characters) in `text`."""
    return sum(c.isascii() and c.isalpha() for c in text), sum(is_han(c) for c in text)


def is_chinese(text):
    """True if `text` is mostly Chinese: decides which TTS voice reads it."""
    latin, han = count_letters(text)
    return han > 0 and han >= latin / 3  # a Chinese character carries about a word; latin counts letters


class Robot:
    """The voice service (speaker, light strip) and rt/audio_msg (recognised speech, play state). From chat.py."""

    def __init__(self, interface, use_led):
        from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        from unitree_sdk2py.g1.audio.g1_audio_api import ROBOT_API_ID_AUDIO_TTS
        from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient
        from unitree_sdk2py.idl.std_msgs.msg.dds_ import String_

        ChannelFactoryInitialize(0, interface)
        self.client = AudioClient()
        self.client.SetTimeout(10.0)
        self.client.Init()
        self._tts_api = ROBOT_API_ID_AUDIO_TTS
        self._tts_index = 0
        self.use_led = use_led

        self.heard = queue.Queue()  # recognised utterances
        self.speaking = threading.Event()
        self.stopped_at = 0.0
        self._sub = ChannelSubscriber("rt/audio_msg", String_)
        self._sub.Init(self._on_audio_msg, 10)

        code, data = self.client.GetVolume()
        if code != 0:
            sys.exit(f"The voice service didn't answer (GetVolume error {code}); check the interface.")
        print(f"voice service ok, volume {data}")

    def _on_audio_msg(self, msg):
        try:
            d = json.loads(msg.data)
        except (ValueError, TypeError):
            return
        if "play_state" in d:
            if d["play_state"] == 1:
                self.speaking.set()
            else:
                self.speaking.clear()
                self.stopped_at = time.monotonic()
        elif d.get("text"):
            # One whole utterance per message, even though is_final comes as false (measured 2026-12-01).
            lang = str(d.get("language") or "").strip("<|>")
            self.heard.put((time.monotonic(), d["text"].strip(), lang))

    def say(self, text, speaker):
        """Speak `text` with voice `speaker`; wait until the robot has finished (play_state), or an estimate."""
        # Our own TtsMaker call: the SDK's never counts its message index up.
        self._tts_index += 1
        request = json.dumps({"index": self._tts_index, "text": text, "speaker_id": speaker})
        code, _ = self.client._Call(self._tts_api, request)
        if code != 0:
            print(f"  (TtsMaker error {code})")
            return
        estimate = 1.0 + len(text.split()) / 2.5  # ~150 words a minute
        if self.speaking.wait(timeout=3.0):
            deadline = time.monotonic() + estimate + 10
            while self.speaking.is_set() and time.monotonic() < deadline:
                time.sleep(0.05)
        else:
            time.sleep(estimate)  # no play_state arrived; guess
            self.stopped_at = time.monotonic()

    def led(self, rgb):
        if self.use_led:
            self.client.LedControl(*rgb)

    def next_heard(self):
        """Block until a usable utterance arrives; skip echoes of the robot and noise turned into junk."""
        while True:
            at, text, lang = self.heard.get()
            if self.speaking.is_set() or at - self.stopped_at < ECHO_GUARD_S:
                print(f"  (ignored while/just after speaking: {text!r})")
                continue
            if sum(count_letters(text)) < MIN_LETTERS:
                print(f"  (ignored as noise [{lang}]: {text!r})")
                continue
            return text

    def close(self):
        self.led(LED_OFF)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("interface", nargs="?", help="network interface to the robot, e.g. eth10")
    parser.add_argument("--type", action="store_true", help="type your questions instead of speaking")
    parser.add_argument("--no-robot", action="store_true", help="don't touch the robot: type, replies only printed")
    parser.add_argument("--led", action="store_true", help="light strip: blue listening, orange thinking, green speaking")
    parser.add_argument("--model", default="qwen2.5vl:7b", help="Ollama vision model (default: %(default)s)")
    parser.add_argument("--image", help="use this picture instead of the camera (testing)")
    parser.add_argument("--sensor", type=int, default=0, help="head camera sensor id, 0 or 1 (default: %(default)s)")
    parser.add_argument("--width", type=int, default=1280,
                        help="frame width sent to the model; smaller = faster (default: %(default)s)")
    parser.add_argument("--en-voice", type=int, default=ENGLISH_VOICE, metavar="ID",
                        help="TtsMaker speaker_id for English replies (default: %(default)s)")
    parser.add_argument("--zh-voice", type=int, default=CHINESE_VOICE, metavar="ID",
                        help="TtsMaker speaker_id for Chinese replies (default: %(default)s)")
    parser.add_argument("--url", default=OLLAMA_URL, help="Ollama chat URL (default: %(default)s)")
    args = parser.parse_args()
    if not args.no_robot and not args.interface:
        parser.error("give the interface (e.g. eth10), or --no-robot")
    speak_in = not (args.type or args.no_robot)

    camera = FixedImage(args.image) if args.image else FrameGrabber(args.sensor, args.width, fps=2)
    chat = VisionChat(args.model, args.url, system=SYSTEM)
    robot = None
    try:
        robot = None if args.no_robot else Robot(args.interface, args.led)
        print("Starting the camera..." if not args.image else f"Using {args.image}")
        camera.wait_for_first_frame()
        how = "Wake the robot and speak to it (wake-up mode, L1+L2)." if speak_in else "Type and press Enter."
        print(f"Ready. Model: {args.model}. {how} Ctrl-C to quit.\n")

        while True:
            if robot:
                robot.led(LED_LISTEN)
            if speak_in:
                text = robot.next_heard()
                print(f"you (heard): {text}")
            else:
                text = input("you: ").strip()
                if not text:
                    continue

            if not camera.running():
                print("(the camera stopped; restart the script)")
                break
            frame = camera.latest()
            if frame is None:
                print("(no frame yet)")
                continue
            _, jpeg = frame

            if robot:
                robot.led(LED_THINK)
            print("robot: ", end="", flush=True)
            try:
                answer, first_word_s, total_s = chat.ask(text, jpeg)
            except (RuntimeError, urllib.error.URLError, TimeoutError) as e:
                print(f"\n  ({e}; is Ollama running and the model pulled? `ollama list`)")
                continue
            answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
            first = f"{first_word_s:.1f}s" if first_word_s is not None else "-"
            print(f"  [first word {first}, total {total_s:.1f}s]")
            if robot and answer:
                robot.led(LED_SPEAK)
                robot.say(answer, args.zh_voice if is_chinese(answer) else args.en_voice)
            print()
    except (KeyboardInterrupt, EOFError):
        print()
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        camera.stop()
        if robot:
            robot.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
