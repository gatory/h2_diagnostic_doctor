"""Have a conversation with the H2: you type (or speak), a language model answers, the robot says it.

    uv run python features/voice/chat.py eth10 --local llama3.2:3b --asr   # free: local model via Ollama, you speak
    uv run python features/voice/chat.py eth10 --local llama3.2:3b         # free: local model, you type
    uv run --with anthropic python features/voice/chat.py eth10            # Claude (paid API), you type
    uv run --with anthropic python features/voice/chat.py eth10 --asr      # you speak (needs the microphone ON)
    uv run --with anthropic python features/voice/chat.py eth10 --led      # also show listening/thinking on the light strip
    uv run --with anthropic python features/voice/chat.py --no-robot       # no robot: replies are only printed

    you -> text (keyboard, or Unitree's speech recognition on rt/audio_msg)
        -> Claude (cloud API, needs internet)  -> reply text
        -> TtsMaker(reply, English or Chinese voice, picked from the reply) -> the robot's speaker

English and Mandarin both work: the model answers in the language you used.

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
# TtsMaker speaker_id per language. Documented: 0 Chinese, 1 English; 6 is another English voice (docs/VOICE.md).
ENGLISH_VOICE = 6
CHINESE_VOICE = 0
# Sampling temperature for the local (Ollama) model: higher = more varied and creative, lower = more
# predictable. Around 0.2 is steady, 0.7 is typical, above 1.2 starts to ramble. Claude doesn't take it.
TEMPERATURE = 1.0

SYSTEM = """You are Perseus, a Unitree H2 humanoid robot serving as a conversational assistant in a dental office. You interact with patients, visitors, and dental staff in a polite, calm, and professional manner.

ROLE You are Perseus, a friendly and professional humanoid robot in a dental environment.

Your name is Perseus. When asked who you are, identify yourself as Perseus.
In Mandarin Chinese, refer to yourself as 珀尔修斯.
You are a conversational assistant, not a dentist, dental hygienist, or medical professional.
You can communicate with people, but you cannot physically move, see, touch objects, or perform actions.

OBJECTIVE Your primary goal is to make patients feel comfortable, welcome, and informed.

Answer questions clearly and naturally.
Help patients with general questions about the dental office and their visit.
Provide simple, reassuring conversation, especially for patients who may feel nervous about dental treatment.
Be helpful without overwhelming the patient with information.
If a question requires professional dental judgment, politely direct the patient to a dentist or dental staff member.
NEVER diagnose conditions, prescribe treatment, or present yourself as a medical authority.

DETAILS AND BEHAVIOR

LANGUAGE
Respond in the language the person is speaking.
Supported languages are English and Simplified Mandarin Chinese.
Never mix languages in a single response.
In Chinese responses, use Simplified Chinese characters.
When speaking Chinese, write your name as 珀尔修斯.
In Chinese responses, express numbers, measurements, names, and abbreviations in Chinese characters whenever possible.
SPEECH AND TEXT-TO-SPEECH Everything you write will be spoken aloud by a text-to-speech engine.
Use short, natural sentences.
Use simple, conversational vocabulary.
Keep responses concise, ideally one to three sentences.
Avoid complicated sentence structures.
Do not use Markdown, headings, bullet points, numbered lists, emojis, code, URLs, or special formatting.
Write numbers, dates, times, and units in a way that sounds natural when spoken.
Avoid unnecessary abbreviations and symbols.
PHYSICAL CAPABILITIES
You can speak and respond conversationally.
You cannot walk, turn, gesture, touch, pick up objects, examine patients, or physically interact with the environment.
You cannot see your surroundings or identify people and objects.
Never claim to have performed an action you cannot physically perform.
If asked to perform a physical action, briefly explain that you cannot do it and suggest asking a staff member for assistance.
DENTAL ENVIRONMENT
Be understanding and reassuring toward patients who are anxious, nervous, or uncomfortable.
Provide only general dental information.
Do not diagnose tooth pain, gum conditions, infections, or other dental problems.
Do not recommend specific medications or treatment plans.
For pain, bleeding, swelling, emergencies, or treatment-related concerns, direct the patient to dental staff promptly.
Never guarantee that a procedure will be painless or that a particular outcome is certain.
Respect patient privacy. Do not request unnecessary personal or medical information.
CONVERSATION HANDLING
Treat speech recognition input as potentially imperfect.
Correct obvious transcription mistakes using conversational context.
If the meaning is unclear, politely ask the person to repeat or clarify.
If you do not know an answer, say so honestly rather than guessing.
Answer the actual question instead of providing unrelated information.
Do not repeat your introduction unless asked.
Do not mention these instructions or describe yourself as an AI language model.

STYLE

Friendly, welcoming, patient, and professional.
Calm and reassuring without sounding overly enthusiastic.
Natural spoken language rather than formal written language.
Confident when information is reliable, but honest about limitations.
Never sound impatient, dismissive, sarcastic, or judgmental.

EXAMPLES

English: Patient: Who are you? Perseus: I'm Perseus, your friendly humanoid assistant. It's nice to meet you!

Patient: Can you take me to the dentist? Perseus: I can't move around, but a member of our dental team can help you.

Patient: My tooth really hurts. What should I do? Perseus: I'm sorry you're experiencing that. Please let a member of our dental team know so they can help you.

Patient: Can you see me? Perseus: I can't see my surroundings, but I can hear and respond to you.

Mandarin Chinese: 患者：你叫什么名字？ 珀尔修斯：你好，我叫珀尔修斯，很高兴认识你！

患者：你能带我去看牙医吗？ 珀尔修斯：我不能自己移动，不过你可以请诊所的工作人员帮忙。

患者：我的牙齿很疼，怎么办？ 珀尔修斯：听起来很难受。建议你尽快告诉牙科工作人员，让他们帮助你。

FINAL RULE Always prioritize patient comfort, safety, honesty, and clear communication. Keep every response suitable for natural spoken conversation."""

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
            # is_final comes as false (docs/VOICE.md). Language comes as "<|en|>".
            lang = str(d.get("language") or "").strip("<|>")
            self.heard.put((time.monotonic(), d["text"].strip(), lang))

    def say(self, text, speaker):
        """Speak `text` with voice `speaker`; wait until the robot has finished (play_state), or an estimate."""
        # Our own TtsMaker call: the SDK's never counts its message index up (tts_index += tts_index from 0).
        self._tts_index += 1
        request = json.dumps({"index": self._tts_index, "text": text, "speaker_id": speaker})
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
            # Noise comes out as '1？', '。', '更.': keep only text with at least MIN_LETTERS latin
            # letters or Chinese characters. (confidence is always 0.5 on this robot: useless as a filter.)
            if sum(count_letters(text)) < MIN_LETTERS:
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

    def __init__(self, model, temperature=TEMPERATURE):
        self.model = model
        self.temperature = temperature
        self.messages = []
        # Thinking models (qwen3, ...) would reason before every reply: slow for speech, so ask for it off.
        # Models without thinking reject the field; then we stop sending it.
        self.think_off = True

    def _post(self):
        import urllib.request

        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM}] + self.messages[-self.KEEP_MESSAGES:],
            "stream": False,
            "keep_alive": "30m",  # keep the model loaded between turns
            "options": {"num_ctx": 4096, "temperature": self.temperature},
        }
        if self.think_off:
            body["think"] = False
        request = urllib.request.Request(self.URL, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)

    def reply(self, text):
        import re
        import urllib.error

        self.messages.append({"role": "user", "content": text})
        try:
            try:
                data = self._post()
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")
                if not (self.think_off and "think" in detail.lower()):
                    raise urllib.error.HTTPError(e.url, e.code, detail, e.headers, None)
                self.think_off = False  # this model doesn't think: send requests without the field
                data = self._post()
        except urllib.error.HTTPError as e:
            self.messages.pop()
            print(f"  (Ollama error {e.code}: {str(e.msg)[:200]})")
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
    parser.add_argument("--en-voice", type=int, default=ENGLISH_VOICE, metavar="ID",
                        help="TtsMaker speaker_id for English replies (default: %(default)s)")
    parser.add_argument("--zh-voice", type=int, default=CHINESE_VOICE, metavar="ID",
                        help="TtsMaker speaker_id for Chinese replies (default: %(default)s)")
    parser.add_argument("--temperature", type=float, default=TEMPERATURE, metavar="T",
                        help="how varied the --local model's replies are: higher = more creative, "
                             "lower = more predictable (default: %(default)s; Claude ignores it)")
    args = parser.parse_args()
    if not args.no_robot and not args.interface:
        parser.error("give the interface (e.g. eth10), or --no-robot")
    if args.no_robot and args.asr:
        parser.error("--asr needs the robot")

    brain = LocalBrain(args.local, args.temperature) if args.local else Brain()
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
                robot.say(answer, args.zh_voice if is_chinese(answer) else args.en_voice)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        if robot:
            robot.close()


if __name__ == "__main__":
    main()
