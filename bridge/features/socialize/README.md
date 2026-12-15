# Socialize mode

Our own mode on top of Unitree's FSM: the H2 notices someone, greets them, talks, says goodbye. **Talks only, never moves the robot.** Standalone, never imported by `h2_bridge`. Plan and build order: `temp/backlog.md`, "Socialize mode".

```
uv run python features/socialize/run.py --config features/socialize/offline.toml   # no robot, no model: type to talk
uv run python features/socialize/run.py                                              # on the robot (config.toml)
uv run pytest features/socialize/tests                                               # from bridge/
```

On the robot it needs the mic on (wake-up mode, L1+L2 on the remote, see `docs/voice.md`) and Ollama running with the model named in `config.toml`. With `brain = "vllm"` it needs a vLLM server instead (port 8000; not installed on the Thor yet).

## Turning it on and off

With `gate = "remote"` the mode starts off. The button combo in `[gate.remote]` turns it on and off at any time, whatever FSM state the robot is in. Offline, `/toggle` does the same. `gate = "always"` turns it on at start.

We only listen to the remote: Unitree's controller still sees the same press. **R2 + A is "run" on the G1 and unchecked on the H2**, so before using a combo, try it on the gantry in Damp, Ready and Walk with `h2-doctor watch` open, and pick another if the robot reacts.

**Future: our own FSM state.** Today socialize is a feature running beside Unitree's FSM: the robot still reports Damp, Ready, Walk, and doesn't know about it. We hope to make it a real FSM state of the robot later. Open: whether Unitree's controller lets us add one at all; the SDK calls we use only switch between states it already has.

## How it fits together

- `machine.py`: the state machine, pure: `step(mode, event, now, settings) -> Step(mode, actions)`. States `off -> idle -> noticing -> greeting -> talking -> parting -> idle`. Not allowed / stop cut off speech from any state.
- `settings.py` / `[mode]` in `config.toml`: greeting and goodbye words, `notice_s`, `silence_s`, the fixed greeting and farewell lines.
- `stages.py`: every stage implementation + the registries (`GATES`, `EARS`, `BRAINS`, `VOICES`, `LIGHTS`). A stage is any object with that stage's methods, no base class.
- `config.toml`: picks each stage by name, plus each stage's options (`[brain.ollama]`, `[voice.tts_maker]`, ...). `offline.toml` is laid over it with `--config`. Voices are per language (`voices = { en = ..., zh = ... }`).
- `remote_toggle.py`: turns the remote's held buttons into one toggle per press.
- `config.py`: loads the files, builds the stages.
- `kokoro_voice.py`: the Kokoro voice, one sentence at a time, sent just ahead of playback.
- `robot.py`: the H2's voice service (speaker, light strip, `rt/audio_msg`) and the remote's buttons, opened once, only if a stage needs it.
- `run.py`: the driver. Main loop = events in (typed text, ears, gate, ticks, speech done) -> `step` -> actions out. Say / Answer run in a `Speaker` thread (brain, then voice) so a cut-off can stop them.
- `prompt.txt`: the brain's system prompt (from `voice/chat.py`, with its ALWAYS diagnose fixed to NEVER).

## Kokoro (the English voice)

Set up once per computer, from `bridge/` (~350 MB, into the gitignored `models/`):

```
uv sync --group voice
sh features/socialize/get_kokoro.sh
uv run python features/socialize/run.py --config features/socialize/offline_voice.toml   # hear it on this computer
```

A plain `uv sync` removes the package again. The voice is `voice = "bm_lewis"` in `[voice.kokoro]`: first letter `a` American / `b` British, second `f` / `m`; a wrong name lists them all. No emotion control. To go back to the robot's own voice: `voices = { en = "tts_maker", ... }`.

Licences: the Kokoro model is Apache 2.0, but its text-to-phoneme step (phonemizer, eSpeak NG) is GPL 3: check that before shipping this in a product.

## Swapping a stage

Change its name in `config.toml`. A new one: a class in `stages.py`, one line in its registry, its options under `[<stage>.<name>]`. Every run writes `bridge/outputs/socialize/<date>/timings_<time>.jsonl` (brain, reply delay = heard -> the voice stage starts, voice; `first_sound_s` is what Kokoro adds before any sound), tagged with the stage names, so swaps compare on the same numbers.

## Known limits

- Speech heard while the robot speaks is dropped (the ears can't tell it from the robot's own voice yet).
- Cutting off `tts_maker` is untested on the robot. It has no stop call of its own, so `cut_off` in `[voice.tts_maker]` picks what to try: `play_stop` (Unitree's `PlayStop`, meant for `PlayStream`) or `silence` (a short silent `PlayStream`, hoping it interrupts). `uv run python features/socialize/cut_off_test.py eth10` tries both. If neither works, the robot finishes its sentence.
- Noticing is typed (`/seen`, `/lost`) until vision does it.
- The FSM state is not checked, and losing the remote doesn't turn the mode off: use `/deny`, `/quit` or Ctrl-C.
