"""Have a conversation with the H2: you type (or speak), a language model answers, the robot says it.

    uv run python voice_tests/chat.py eth10 --local llama3.2:3b --asr   # free: local model via Ollama, you speak
    uv run python voice_tests/chat.py eth10 --local llama3.2:3b         # free: local model, you type
    uv run --with anthropic python voice_tests/chat.py eth10            # Claude (paid API), you type
    uv run --with anthropic python voice_tests/chat.py eth10 --asr      # you speak (needs the microphone ON)
    uv run --with anthropic python voice_tests/chat.py eth10 --led      # also show listening/thinking on the light strip
    uv run --with anthropic python voice_tests/chat.py --no-robot       # no robot: replies are only printed

    you -> text (keyboard, or Unitree's speech recognition on rt/audio_msg)
        -> Claude (cloud API, needs internet)  -> reply text
        -> TtsMaker(reply, English voice)       -> the robot's speaker

--local needs Ollama running on this machine (`ollama pull <model>` first); no key, no internet.
Without --local: needs ANTHROPIC_API_KEY in the environment (or an `ant auth login` profile). Never
put the key in the repo. `--with anthropic` adds the SDK for this run only; it's not
a dependency of h2_bridge.

TALKS ONLY: it never moves the robot, and Claude gets no tools. Plays sound, and
sets the light strip with --led. Test script, not part of h2_bridge.
"""

import argparse
import json
import queue
import sys
import threading
import time

MODEL = "claude-opus-5-5"
EFFORT = "low"  # chat: quick answers; raise it if the replies are too shallow
MAX_TOKENS = 4000  # includes thinking; the prompt keeps spoken replies short anyway
ENGLISH = 1  # TtsMaker speaker_id: 1 English, 0 Chinese

SYSTEM = """You are the voice of a Unitree H2 humanoid robot, talking with people in a lab.
Everything you write is read aloud by a text-to-speech engine, so:
- Answer in one to three short spoken sentences unless asked for more.
- Plain words only: no markdown, lists, emoji, code, or URLs. Write numbers and units as they're spoken.
- English only (the voice can't mix languages).
You can talk, but you can't move, see, or act: if asked to, say so briefly.
The input may come from speech recognition and contain mistakes; if it makes no sense, ask them to repeat."""

LED_LISTEN, LED_THINK, LED_SPEAK, LED_OFF = (0, 0, 255), (255, 160, 0), (0, 255, 0), (0, 0, 0)
ECHO_GUARD_S = 1.0  # ignore speech recognised this soon after the robot stops talking (it hears itself)
MIN_LETTERS = 2  # an utterance needs at least this many latin letters, else it's noise


class Robot:
    """The voice service (speaker, light strip) and rt/audio_msg (recognised speech, play state)."""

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

        self.heard = queue.Queue()  # final speech-recognition texts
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
            # Non-streaming ASR (the default): every message is one whole utterance, even though
            # is_final comes as false (measured 2026-12-01). Language comes as "<|en|>".
            lang = str(d.get("language") or "").strip("<|>")
            self.heard.put((time.monotonic(), d["text"].strip(), lang))

    def say(self, text):
        """Speak `text` and wait until the robot has finished (play_state), or a word-count estimate."""
        # Our own TtsMaker call: the SDK's never counts its message index up (tts_index += tts_index from 0).
        self._tts_index += 1
        request = json.dumps({"index": self._tts_index, "text": text, "speaker_id": ENGLISH})
        code, _ = self.client._Call(self._tts_api, request)
        if code != 0:
            print(f"  (TtsMaker error {code})")
            return
        estimate = 1.0 + len(text.split()) / 2.5  # ~150 words a minute
        started = self.speaking.wait(timeout=3.0)
        if started:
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
            # Noise comes out as '1？', '。', '更.': keep only text with at least MIN_LETTERS latin letters.
            # (confidence is always 0.5 on this robot, so it can't be used to filter.)
            if sum(c.isascii() and c.isalpha() for c in text) < MIN_LETTERS:
                print(f"  (ignored as noise [{lang}]: {text!r})")
                continue
            return text

    def close(self):
        self.led(LED_OFF)


class Brain:
    """Claude with the conversation so far."""

    def __init__(self):
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.messages = []

    def reply(self, text):
        anthropic = self.anthropic
        self.messages.append({"role": "user", "content": text})
        try:
            response = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=SYSTEM,
                messages=self.messages,
                output_config={"effort": EFFORT},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # if a safety check declines, another model answers instead
            )
        except anthropic.AuthenticationError:
            sys.exit("Claude: invalid or missing API key (set ANTHROPIC_API_KEY).")
        except anthropic.RateLimitError:
            self.messages.pop()
            return "I'm being rate limited. Please wait a moment and try again."
        except anthropic.APIStatusError as e:
            self.messages.pop()
            print(f"  (Claude API error {e.status_code}: {e.message})")
            return "Sorry, something went wrong on my side."
        except anthropic.APIConnectionError:
            self.messages.pop()
            return "I can't reach the internet right now."

        if response.stop_reason == "refusal":
            self.messages.pop()  # keep the declined turn out of the history
            return "Sorry, I can't help with that."
        # Keep the whole content (thinking blocks included): the API expects them back unchanged.
        self.messages.append({"role": "assistant", "content": response.content})
        text = " ".join(b.text for b in response.content if b.type == "text").strip()
        return text or "Sorry, I lost my train of thought."


class LocalBrain:
    """A local model served by Ollama on this machine (free, offline). Same interface as Brain."""

    URL = "http://127.0.0.1:11434/api/chat"
    KEEP_MESSAGES = 20  # recent turns sent along; older ones are dropped to keep replies fast

    def __init__(self, model):
        self.model = model
        self.messages = []

    def reply(self, text):
        import re
        import urllib.error
        import urllib.request

        self.messages.append({"role": "user", "content": text})
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM}] + self.messages[-self.KEEP_MESSAGES:],
            "stream": False,
            "keep_alive": "30m",  # keep the model loaded between turns
            "options": {"num_ctx": 4096},
        }).encode()
        request = urllib.request.Request(self.URL, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = json.load(response)
        except urllib.error.HTTPError as e:
            self.messages.pop()
            print(f"  (Ollama error {e.code}: {e.read().decode(errors='replace')[:200]})")
            return "Sorry, something went wrong on my side."
        except (urllib.error.URLError, TimeoutError) as e:
            self.messages.pop()
            print(f"  (can't reach Ollama at {self.URL}: {e}; is it running? `ollama serve`)")
            return "My local brain isn't running."

        answer = data.get("message", {}).get("content", "")
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()  # thinking models
        if not answer:
            self.messages.pop()
            return "Sorry, I lost my train of thought."
        self.messages.append({"role": "assistant", "content": answer})
        return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("interface", nargs="?", help="network interface to the robot, e.g. eth10")
    parser.add_argument("--asr", action="store_true", help="listen with Unitree's speech recognition instead of typing")
    parser.add_argument("--led", action="store_true", help="light strip: blue listening, orange thinking, green speaking")
    parser.add_argument("--no-robot", action="store_true", help="don't touch the robot: just print the replies")
    parser.add_argument("--local", metavar="MODEL", help="use this Ollama model on the Thor instead of Claude, e.g. llama3.2:3b")
    args = parser.parse_args()
    if not args.no_robot and not args.interface:
        parser.error("give the interface (e.g. eth10), or --no-robot")
    if args.no_robot and args.asr:
        parser.error("--asr needs the robot")

    brain = LocalBrain(args.local) if args.local else Brain()
    robot = None if args.no_robot else Robot(args.interface, args.led)
    print("Talk to the robot. " + ("Speak to it." if args.asr else "Type and press Enter.") + " Ctrl-C to quit.\n")

    try:
        while True:
            if robot:
                robot.led(LED_LISTEN)
            if args.asr:
                text = robot.next_heard()
                print(f"you (heard): {text}")
            else:
                text = input("you: ").strip()
                if not text:
                    continue
            if robot:
                robot.led(LED_THINK)
            started = time.monotonic()
            answer = brain.reply(text)
            print(f"robot ({time.monotonic() - started:.1f} s): {answer}")
            if robot:
                robot.led(LED_SPEAK)
                robot.say(answer)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        if robot:
            robot.close()


if __name__ == "__main__":
    main()
