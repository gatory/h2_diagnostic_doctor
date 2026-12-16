# Socialize mode

Our own mode on top of Unitree's FSM: the H2 notices someone, greets them, talks, says goodbye. **Talks only, never moves the robot.** Standalone, never imported by `h2_bridge`. Plan and build order: `temp/backlog.md`, "Socialize mode".

```
uv run python features/socialize/run.py --config features/socialize/offline.toml   # no robot, no model: type to talk
uv run python features/socialize/run.py                                              # on the robot (config.toml)
uv run pytest features/socialize/tests                                               # from bridge/
```

On the robot it needs the mic on (wake-up mode, L1+L2 on the remote, see `docs/voice.md`) and Ollama running with the model named in `config.toml`. With `brain = "vllm"` it needs a vLLM server instead (port 8000; not installed on the Thor yet).

## State (2026-12-15)

**Works on the robot:** a spoken conversation in English (Kokoro `bm_lewis`) and Chinese (the robot's own voice), on / off with R2 + A, going quiet when turned off mid-sentence (checked with the English voice), forgetting the conversation, the farewell after silence, and greeting / goodbye by camera (2 arrivals out of 2).

**Built, not yet tried on the robot:** speaking from the first sentence while the rest is written, loading the model at start, joining a question spoken in parts, showing nothing while off, `near_height` 0.55.

**To beat:** about 4.4 s on average from hearing someone to the first sound (2.6-7.4 s), and about 17 s for the first reply, both measured before those changes. Now compare `reply_delay` with the 4.4 s.

**Not written / not installed:** the FSM gate (the mode runs in any FSM state for now), a vLLM server (the `vllm` brain is only tested against a fake one).

**Before real patients:** the timings file saves what people say and the answers as text.

## Turning it on and off

With `gate = "remote"` the mode starts off. The button combo in `[gate.remote]` turns it on and off at any time, whatever FSM state the robot is in. Offline, `/toggle` does the same. `gate = "always"` turns it on at start.

We only listen to the remote: Unitree's controller still sees the same press. On our H2, R2 + A does nothing else in any mode (checked 2026-12-15), although it's "run" on the G1. Before using another combo, or after a firmware update, try it on the gantry in Damp, Ready and Walk with `h2-doctor watch` open.

While the mode is off, what people say nearby is neither shown nor answered.

**Future: our own FSM state.** Today socialize is a feature running beside Unitree's FSM: the robot still reports Damp, Ready, Walk, and doesn't know about it. We hope to make it a real FSM state of the robot later. Open: whether Unitree's controller lets us add one at all; the SDK calls we use only switch between states it already has.

## How it fits together

- `machine.py`: the state machine, pure: `step(mode, event, now, settings) -> Step(mode, actions)`. States `off -> idle -> noticing -> greeting -> talking -> parting -> idle`. Not allowed / toggle / stop cut off speech and forget the conversation, from any state.
- `settings.py` / `[mode]` in `config.toml`: greeting and goodbye words, `notice_s`, `silence_s`, the fixed greeting and farewell lines.
- `stages.py`: every stage implementation + the registries (`GATES`, `EYES`, `EARS`, `BRAINS`, `VOICES`, `LIGHTS`). A stage is any object with that stage's methods, no base class.
- `config.toml`: picks each stage by name, plus each stage's options (`[brain.ollama]`, `[voice.tts_maker]`, ...). `--config` lays another file over it: `camera.toml` (robot, with the camera), `offline.toml` (typing only), `offline_voice.toml` (+ the real voice on this computer), `offline_camera.toml` (+ its webcam). Voices are per language (`voices = { en = ..., zh = ... }`).
- `remote_toggle.py`: turns the remote's held buttons into one toggle per press.
- `config.py`: loads the files, builds the stages.
- `kokoro_voice.py`: the Kokoro voice, one sentence at a time, sent just ahead of playback.
- `person_camera.py`: the camera eyes (relay stream, detector); `presence.py`: the pure rules for arrived / left.
- `robot.py`: the H2's voice service (speaker, light strip, `rt/audio_msg`) and the remote's buttons, opened once, only if a stage needs it.
- `run.py`: the driver. Main loop = events in (typed text, ears, eyes, gate, ticks, answer started, speech done) -> `step` -> actions out. Say / Answer run in a `Speaker` thread (brain, then voice) so a cut-off can stop them.
- `prompt.txt`: the brain's system prompt (from `voice/chat.py`, with its ALWAYS diagnose fixed to NEVER).

## Setup

Once per computer, from `bridge/` (~375 MB, into the gitignored `models/`):

```
uv sync --group socialize
sh features/socialize/get_models.sh
uv run python features/socialize/run.py --config features/socialize/offline_voice.toml   # hear it on this computer
```

A plain `uv sync` removes the packages again.

## Kokoro (the English voice)

The voice is `voice = "bm_lewis"` in `[voice.kokoro]`: first letter `a` American / `b` British, second `f` / `m`; a wrong name lists them all. No emotion control. To go back to the robot's own voice: `voices = { en = "tts_maker", ... }`.

Licences: the Kokoro model is Apache 2.0, but its text-to-phoneme step (phonemizer, eSpeak NG) is GPL 3: check that before shipping this in a product.

## Noticing people (the camera)

`eyes = "camera"` greets someone who comes close and stays about 2 s, and says goodbye when they have been gone `gone_s`. `eyes = "typed"` is `/seen` and `/lost` by hand. The picture comes from the camera relay (`camera_relay/`, a boot service on the Thor); YOLOX-tiny (Apache 2.0) finds people on the CPU. No picture is kept, and it can't tell who someone is.

```
uv run python features/socialize/person_camera.py                                    # prints how tall you are in the picture
uv run python features/socialize/run.py --config features/socialize/camera.toml      # on the robot

uv run python camera_relay/webcam_relay.py                                           # this computer's webcam instead ...
uv run python features/socialize/run.py --config features/socialize/offline_camera.toml   # ... in another terminal
```

`near_height` decides "close": the person's height as a share of the picture. Measured on the robot 2026-12-15 with one adult: 0.48 at one spot, 0.61 at a closer one; **0.55** lies between. To choose it yourself: stand where the robot should greet you, read the number, and set it a little lower.

- Someone who stays after the goodbye isn't greeted again; they can speak, or leave and come back.
- Someone already there when the mode is turned on is greeted. Someone who arrives during a goodbye is greeted after it.
- No camera: it says so, keeps retrying, and everything else works. A conversation then ends on goodbye or silence only.
- It follows "somebody", not a person: if one leaves as another steps up, it's the same visit.
- The camera runs the whole time the program does, also while the mode is off.

## Answering fast, but not too fast

- The brain hands over each sentence as soon as it's written. Kokoro speaks the first one while the rest is still being written; `tts_maker` (Chinese) waits for the whole answer, because separate calls would leave gaps.
- Ollama loads the model when the program starts ("the model is ready after ...") and keeps it for `keep_alive` (4 h).
- People pause mid-sentence, and the recogniser sends each part on its own. What is heard while the answer is still being thought about is added to the question, and the answer starts over.
- `patience_s` (`[mode]`) is the shortest time between hearing someone and answering. Too short: a second part comes too late and is lost. Too long: it feels slow.

## Swapping a stage

Change its name in `config.toml`. A new one: a class in `stages.py`, one line in its registry, its options under `[<stage>.<name>]`. Every run writes `bridge/outputs/socialize/<date>/timings_<time>.jsonl` (`reply_delay` = last heard -> the first sound, what the person waits; `brain` = until the whole answer was taken over by the voice, with `first_sentence_s`; `voice` includes waiting for the rest of the answer), tagged with the stage names, so swaps compare on the same numbers.

## Known limits

- Speech heard while the robot speaks is dropped (the ears can't tell it from the robot's own voice yet).
- Cutting off `tts_maker` is untested on the robot. It has no stop call of its own, so `cut_off` in `[voice.tts_maker]` picks what to try: `play_stop` (Unitree's `PlayStop`, meant for `PlayStream`) or `silence` (a short silent `PlayStream`, hoping it interrupts). `uv run python features/socialize/cut_off_test.py eth10` tries both. If neither works, the robot finishes its sentence.
- The camera eyes: only tried with one adult, at two distances. Shorter people, wheelchairs and passers-by are still to check.
- The FSM state is not checked, and losing the remote doesn't turn the mode off: use `/deny`, `/quit` or Ctrl-C.
