# Voice tests

**Full write-up with every command: [`docs/VOICE.md`](../../../docs/VOICE.md).**

First steps towards talking with the H2. Standalone scripts: not part of `h2_bridge` and never imported by it. They never move the robot.

The speaker, the 4-microphone array and the light strip hang off Unitree's PC1 (192.168.123.161), run by `vui_service`. The Thor has no audio hardware of its own, so everything here goes through that service over DDS, or through its microphone multicast. API: Unitree's H2 "VuiClient Service Interface" page (the G1 `AudioClient`; needs `vui_service >= 2.3.0.1`).

| File | Does | Changes anything? |
|---|---|---|
| `say.py` | GetVolume, then speaks (`TtsMaker`, English voice) or plays a WAV (`PlayStream`) | plays sound; sets volume/LED only with `--volume` / `--led` |
| `listen.py` | prints `rt/audio_msg` (recognised speech, speaker start/stop); `--mic` shows the microphone level, `--record N` saves N s to a WAV | no, read-only |
| `chat.py` | conversation: you type (or speak, `--asr`) -> Claude (cloud API) -> the robot says the reply | plays sound; light strip only with `--led` |

## Conversation (`chat.py`)

**Free, local (recommended):** Ollama on the Thor runs the model on its GPU (checked 2026-12-01: GPU power ~2 W -> ~30 W while answering, CPU idle). Install once with `curl -fsSL https://ollama.com/install.sh | sh`, then `ollama pull llama3.2:3b`:

```bash
uv run python features/voice/chat.py eth10 --local llama3.2:3b --asr   # you speak (wake-up mode, L1+L2)
uv run python features/voice/chat.py eth10 --local llama3.2:3b         # you type
```

**Claude (paid API):** needs internet on the Thor and an Anthropic API key in the environment (`export ANTHROPIC_API_KEY=...` in the shell, never in the repo). The `anthropic` SDK is added for the run only:

```bash
uv run --with anthropic python features/voice/chat.py eth10          # you type, the robot speaks
uv run --with anthropic python features/voice/chat.py eth10 --asr    # you speak (microphone must be ON)
uv run --with anthropic python features/voice/chat.py --no-robot     # try the conversation without the robot
```

Model `claude-opus-5-5` at effort `low`, with the robot's name (Perseus) and short, simple replies (1-2 spoken sentences) set by the system prompt (`MODEL`, `EFFORT`, `SYSTEM` at the top of the file). `--temperature T` (default `TEMPERATURE` = 1.0) sets how varied a `--local` model's replies are: higher is more creative, lower more predictable; Claude doesn't take a temperature. Each reply waits for the robot to finish speaking (`play_state`). With `--asr` it ignores what it hears while speaking and for 1 s after (the robot hearing itself), and anything under 0.5 confidence. Claude gets no tools: the conversation can't move the robot.

## First run (on the Thor, from `bridge/`)

1. Turn the microphone **on** (wake-up mode, in the Unitree app or with the remote). Without it, `listen.py` gets nothing.
2. Terminal 1: `uv run python features/voice/listen.py eth10 --mic`
3. Terminal 2: `uv run python features/voice/say.py eth10`
   - `GetVolume: ok {...}` means the voice service answers.
   - The robot says "Hello, I am H2". Terminal 1 should show `[speaker STARTED]` / `[speaker stopped]`.
4. Speak English to the robot and watch terminal 1: `heard: '...'` shows how well Unitree's offline speech recognition copes with English. That decides whether we need Whisper later.
5. Optional: `listen.py eth10 --record 5`, then play the WAV back on the laptop to hear what the microphone gets.

## Known SDK quirks

- `TtsMaker`'s message index never counts up (`self.tts_index += self.tts_index`, starting at 0). If the first sentence plays and later ones in the same process don't, this is the first suspect.
- `PlayStream` wants raw PCM (16 kHz, mono, 16-bit, no WAV header) and returns `(code, data)`. `PlayStop` always returns 0.
- Don't copy `SetVolume(100)` from Unitree's example: it's a 10 W speaker.

Recordings contain voices: don't commit `*.wav` files from here.
