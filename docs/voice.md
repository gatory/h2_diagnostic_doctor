# Voice: talking with the H2

How the H2 speaks and listens, and how to hold a spoken conversation with it (English or Chinese). Worked out on 2026-12-01 by testing on the robot. The scripts are in `bridge/features/voice/`: standalone test scripts, not part of `h2_bridge` and never imported by it. They play sound and can set the volume and light strip, but **never move the robot**.

## Summary

| Part | Where it is | How we use it |
|---|---|---|
| Speaker (8 Ω, 10 W), 4-microphone array, RGB light strip | wired to **PC1**, Unitree's control PC (`unitree-h2`, 192.168.123.161), run by `vui_service` | through the voice service over DDS, from the Thor |
| Speaking (text to speech, TTS) | `vui_service`, offline | `TtsMaker(text, speaker_id)` |
| Playing your own audio | `vui_service` | `PlayStream` (raw PCM, 16 kHz, mono, 16-bit) |
| Speech recognition (ASR) | `vui_service`, offline | text on `rt/audio_msg` |
| Raw microphone audio | PC1 sends it to UDP multicast `239.168.123.161:5555` | `listen.py --mic` / `--record` |
| Language model (the "brain") | the Thor's GPU, via Ollama (free) | `chat.py --local <model>` |

The Thor itself has **no speaker or microphone** (`aplay -l` lists only HDMI outputs, `arecord -l` nothing).

## The API

Unitree's H2 docs ("VuiClient Service Interface") use the **G1 `AudioClient`** for the H2: `from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient`, service name `"voice"`. It needs `vui_service >= 2.3.0.1` (ours works).

| Call | Does | Notes |
|---|---|---|
| `GetVolume()` | reads the volume (0-100) | read-only; returns `(code, data)` |
| `SetVolume(v)` | sets the volume | a 10 W speaker: raise it in steps |
| `TtsMaker(text, speaker_id)` | speaks the text | returns once accepted; the speech plays afterwards |
| `PlayStream(app, stream_id, pcm)` | plays raw PCM | same `stream_id` continues a stream, a new one interrupts |
| `PlayStop(app)` | stops `PlayStream` | the SDK always returns 0 (it drops the real code; `features/socialize/robot.py` reads it). Whether it stops `TtsMaker` too is untested: `features/socialize/cut_off_test.py` |
| `LedControl(r, g, b)` | light strip colour | |

**Voices (`speaker_id`):** documented are `0` Chinese and `1` English, and one sentence can't mix the two. Other ids exist but aren't documented; we picked **`6` for English** by ear. Chinese uses `0`.

**Python SDK quirks:**
- `TtsMaker`'s message index never counts up (`self.tts_index += self.tts_index`, starting at 0). `chat.py` sends the TTS request itself with an index that counts up.
- `PlayStream` wants raw PCM (strip the WAV header, e.g. with `wave.readframes`) and turns it into a Python list, which is slow for long clips: send ~1 s chunks under one `stream_id`.

## Voice modes: the microphone switch (remote L1 + L2)

**L1 + L2 on the remote** cycles the voice assistant through three modes (the G1's documented combination; it works on the H2 too). No app needed.

| Mode | Microphone and speech recognition |
|---|---|
| **Wake-up mode** | on: wake the robot, then it listens in a "window" that stays open while you keep talking and closes after a pause |
| **Key mode** | listens after a button press (not tested yet) |
| **Close interaction** | **off**: no microphone stream, no speech recognition |

The robot was in close interaction at first: tcpdump showed 0 packets on port 5555.

## What we measured (wake-up mode)

**Microphone stream:**
- Only flows inside a listening window. A window opens with a sound from the robot (`play_state` 1, then 0) and closes with another.
- One UDP packet of **5120 bytes every ~160 ms** (2560 samples at 16 kHz, 16-bit mono). A receive buffer smaller than 5120 bytes cuts every packet and makes recordings choppy (our first `listen.py` used 4096; Unitree's C++ example uses 2048).
- Quiet room about -52 dBFS; speech at about 1 m reaches -35 to -22 dBFS.

**Speech recognition, on `rt/audio_msg` (`std_msgs::msg::dds_::String_`, JSON):**
- One message per utterance, sent after you pause: `{"text": ..., "language": "<|en|>", "confidence": 0.5, "is_final": false, "angle": 0, ...}`.
- `is_final` is **always false** and `confidence` **always 0.5**, so neither is useful. Language comes as `<|en|>` / `<|zh|>` / `<|ja|>`.
- English quality is mixed: short phrases right ("Hello everyone", "Test testing"), longer sentences mangled. Background noise turns into junk like `'1？'`, `'。'`, `'更.'`.
- The same topic carries `{"play_state": 1}` / `{"play_state": 0}` when the speaker starts and stops: used to know when the robot is talking.
- Unitree's built-in assistant did not answer on its own in our tests, so there are no double replies.

## Commands

All on the Thor, from `~/dev/h2_diagnostic_doctor/bridge`, with the interface `eth10`.

**Make it speak:**
```bash
uv run python features/voice/say.py eth10                                  # prints the volume, says the default sentence
uv run python features/voice/say.py eth10 --text "Good morning"            # your own sentence (English voice 1)
uv run python features/voice/say.py eth10 --speaker 6 --text "Hello"       # any voice id
uv run python features/voice/say.py eth10 --chinese --text "你好"          # Chinese voice (0)
uv run python features/voice/say.py eth10 --volume 60 --text "Loud enough?" # set the volume first (0-100), then speak
uv run python features/voice/say.py eth10 --wav hello.wav                  # play a WAV (16 kHz mono 16-bit)
uv run python features/voice/say.py eth10 --led 0,0,255                    # light strip colour
```
Convert any audio for `--wav` with `ffmpeg -i in.mp3 -ar 16000 -ac 1 -sample_fmt s16 out.wav`.

**Listen (read-only):**
```bash
uv run python features/voice/listen.py eth10                # recognised speech + speaker start/stop
uv run python features/voice/listen.py eth10 --mic          # + microphone level once a second
uv run python features/voice/listen.py eth10 --record 10    # + save 10 s of microphone audio to mic_<time>.wav
sudo tcpdump -i eth10 -n -c 10 udp port 5555             # is PC1 sending microphone audio at all?
```
Recordings contain voices: don't commit `mic_*.wav`.

**Hold a conversation:**
1. Put the voice assistant in **wake-up mode** (L1 + L2).
2. Start the conversation (Ollama running, model pulled, see below):
   ```bash
   uv run python features/voice/chat.py eth10 --local qwen3:32b --asr   # you speak
   uv run python features/voice/chat.py eth10 --local qwen3:32b         # you type
   ```
3. Wake the robot and talk. Speak English and it answers in English (voice 6); speak Chinese and it answers in Chinese (voice 0). You can switch from one sentence to the next.

Options: `--en-voice ID` / `--zh-voice ID` (other voices), `--led` (light strip: blue listening, orange thinking, green speaking), `--no-robot` (print replies only, no robot). Without `--local` it uses Claude through the paid Anthropic API instead (`uv run --with anthropic ...` and `ANTHROPIC_API_KEY`).

## How `chat.py` works

```
you speak -> Unitree's ASR (PC1) -> rt/audio_msg (text)
          -> local model (Ollama on the Thor's GPU) -> reply text
          -> TtsMaker(reply, voice 6 or 0) -> the robot's speaker
```

- **Instructions to the model** (`SYSTEM` at the top of `chat.py`): its name is Perseus, 1-2 short and simple spoken sentences, no markdown, answer in the language the person used, never mix languages in one reply.
- **Voice per reply:** mostly Chinese characters -> Chinese voice, otherwise the English voice.
- **Filters on what it hears:** ignores what arrives while the robot speaks and for 1 s after (it hears itself), and anything with fewer than 2 Latin letters or Chinese characters (noise junk).
- **Turn-taking:** after each reply it waits for `play_state` 0 before listening again.
- **Thinking models** (Qwen3): `chat.py` asks Ollama to switch thinking off (`"think": false`), because reasoning before every reply is slow for speech; models without thinking get the request without that field.
- **Never moves the robot:** the model gets no tools.

## Socialize mode: the conversation, grown up (2026-12-15)

`bridge/features/socialize/` is the successor of `chat.py`: the same ears and model, plus states (greeting, goodbye, silence), on / off from the remote (R2 + A), camera noticing and our own English voice. Use it for conversations; `chat.py` stays as the small example. Everything about it is in [its README](../bridge/features/socialize/README.md).

What we learned there about sound on the H2:

- **Our own voice works through `PlayStream`:** Kokoro `bm_lewis`, made on the Thor's CPU, 0.3-1.3 s to the first sound. Send about 1 s at a time, only 0.5 s ahead of playback: then a cut-off has little left to play.
- **Unitree's recogniser splits speech at pauses** and sends each part as its own message ("... I have an appointment." / "At 4 o'clock."). A program that answers the first part must be ready to add the second.
- **It also hears bystanders and noise**, sometimes as short Japanese words (`'あ。'`).
- **Ollama takes about 17 s to load `qwen3:32b`**, so load it before the first question.

Voices considered: Kokoro's female voices sounded monotone (2026-12-15). Wanted: a deep, expressive female voice; next to try is Qwen3-TTS VoiceDesign (Apache 2.0, English and Chinese, the voice is described in words), on the Thor's GPU.

## From the dashboard (Features tab, 2026-12-09)

The bridge can set the speaker volume and the light strip colour from the dashboard's **Features** tab. Speaking and the chat stay in the scripts above. Any browser connected to `server live` (the boot service included) may send them; there's no command key for now (a research robot, and these commands never move it; the key is kept on branch `feat/command_key`, to merge back when wanted). A replay takes no commands.

```bash
uv run h2-doctor server live          # prints "Commands: on (volume and light strip, ...)"
```

| Control | Sends | Notes |
|---|---|---|
| Volume slider | `set_volume` (`SetVolume`, 0-100) | shows the robot's own volume (`GetVolume`, asked every 2 s); sent when you let go |
| Light strip | `set_led` (`LedControl`, r/g/b 0-255) | the robot can't be asked its colour: shows the last one set through the bridge |

Every command is logged to `bridge/outputs/commands/<date>/commands_<time>_<iface>.jsonl` (who, what, the robot's answer, never the key), refused ones too. ws:// isn't encrypted, so the key keeps visitors from changing things by accident; it isn't real security.

## Local model (Ollama, free)

Ollama runs on the Thor's GPU: while answering, `tegrastats` shows GPU power going from about 2 W to about 30 W with the CPU idle.

```bash
curl -fsSL https://ollama.com/install.sh | sh    # once
ollama pull qwen3:32b                            # or another model
ollama list                                      # what's downloaded, and sizes
ollama rm <model>                                # delete a model
```

| Model | Thinking | Speed | Notes |
|---|---|---|---|
| `qwen3:32b` | off (chat.py) | slow, several seconds per reply | good English and Chinese; used on 2026-12-01 |
| `qwen3:30b-a3b-instruct-2507` | none | fast (~3B weights active per word) | check the exact tag at ollama.com/library/qwen3 |
| `qwen2.5:7b` | none | fast | good Chinese |
| `llama3.2:3b` | none | very fast | weak Chinese |

`ollama run <model> --verbose` prints the `eval rate` (tokens per second) after each answer; a spoken reply is about 50-80 tokens.

**Removing Ollama** (installed as a service): `sudo systemctl disable --now ollama`, then remove its binary (`which ollama`), `/etc/systemd/system/ollama.service`, `/usr/share/ollama` (the models), and the `ollama` user and group.

## Open questions

- The wake word, and how key mode behaves (does the microphone stream only after a button press?).
- Whether the volume survives a reboot of the robot.
- Better English recognition: Whisper on the Thor, reading the microphone stream (`listen.py` already receives it), in place of Unitree's ASR.
- A more expressive voice than Kokoro (see "Socialize mode" above).
- Does `PlayStop` or a short silent `PlayStream` cut off `TtsMaker`? (`features/socialize/cut_off_test.py`)
