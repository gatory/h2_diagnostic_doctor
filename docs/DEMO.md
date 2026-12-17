# Demos

What the H2 can show an audience, and the commands for it. The order matters: see [the two rules](#two-rules).

| # | Demo | Moves the robot? | Worked on the robot? |
|---|---|---|---|
| 1 | [Live dashboard](#1-live-dashboard) | no | yes |
| 2 | [The robot speaks](#2-the-robot-speaks) | no | yes |
| 3 | [The robot listens](#3-the-robot-listens) | no | yes |
| 4 | [A conversation](#4-a-conversation) | no | yes |
| 5 | [The robot says what it sees](#5-the-robot-says-what-it-sees) | no | typed: yes; spoken: not tried yet |
| 6 | [The head follows a person](#6-the-head-follows-a-person) | **yes** | yes |
| 7 | [Switch modes from the keyboard](#7-switch-modes-from-the-keyboard) | **yes** | yes, for the modes listed |

Commands run on the Thor, from `~/dev/h2_diagnostic_doctor/bridge`, unless it says otherwise. Log in with plain `ssh`,
not `ssh -X`.

> [!WARNING]
> For demos 6 and 7: read [Safety](../README.md#safety), hang the robot from the gantry with its feet clear, and have
> someone at the e-stop with the remote in hand.

## Before the audience arrives

- [ ] Pull the newest code on the Thor.
- [ ] Wake up the language models. The first answer after a start is much slower:

  ```bash
  ollama list                      # expect qwen3:32b and qwen2.5vl:7b
  ollama run qwen3:32b "hi"
  ollama run qwen2.5vl:7b "hi"
  ```

- [ ] Set the volume for the room (demo 2).
- [ ] For demo 6, put the head near the middle. It won't start otherwise.

### Two rules

1. **Only one program can open a head camera.** The dashboard and demo 6 share it through the camera relay. Demo 5 opens
   the left eye itself, so close the dashboard's camera views and stop demo 6 first.
2. **Demo 6 switches off Unitree's balance control.** Type `restore` at the end, or demo 7 won't start.

## 1. Live dashboard

A good background for all the others. The bridge already runs on the Thor. On your computer:

```bash
cd h2_diagnostic_doctor/dashboard
npm run dev
```

Open <http://localhost:5173>. Details: [SETUP.md](SETUP.md#with-the-robot).

**Show:** the 3D robot copying the real one, and the cameras (Cameras button, or tap L1 on the remote for the left eye).

## 2. The robot speaks

```bash
uv run python features/voice/say.py eth10                                   # prints the volume, says hello
uv run python features/voice/say.py eth10 --volume 60 --text "Loud enough?" # 0-100; raise it in steps
uv run python features/voice/say.py eth10 --speaker 6 --text "Hello, I am Perseus"
uv run python features/voice/say.py eth10 --chinese --text "你好"
uv run python features/voice/say.py eth10 --led 0,0,255                     # light strip, red,green,blue
```

## 3. The robot listens

Switch the microphone on first: press **L1 + L2** on the remote until the robot is in **wake-up mode**. Then:

```bash
uv run python features/voice/listen.py eth10          # what it understood
uv run python features/voice/listen.py eth10 --mic    # and how loud it is
```

Wake the robot (it chimes), then speak. Short sentences work best.

## 4. A conversation

In wake-up mode, as in demo 3. It runs on the Thor, and nothing leaves the robot.

```bash
uv run python features/voice/chat.py eth10 --local qwen3:32b --asr --led   # you speak
uv run python features/voice/chat.py eth10 --local qwen3:32b               # fallback: you type
```

The light strip is blue while it listens, orange while it thinks, and green while it speaks. It answers in the language
you use, English or Chinese. An answer takes several seconds. More: [VOICE.md](VOICE.md).

## 5. The robot says what it sees

```bash
uv run python features/vision/look_chat.py                    # you type, it answers in the terminal
uv run python features/vision/look_chat.py --image photo.jpg  # fallback: a picture instead of the camera
uv run python features/vision/look_talk.py eth10 --led        # you speak, it answers aloud (try it beforehand)
```

**Ask:** "What do you see?", "How many people are in front of you?", "What colour is my shirt?" An answer takes about
10 seconds. `/quit` ends it.

## 6. The head follows a person

This one has its own page, with every step: [HEAD_TRACKING_RUNBOOK.md](HEAD_TRACKING_RUNBOOK.md).

**Show:** walk slowly to the robot's right, then left, then crouch. Walk away: the head holds, then returns to the middle
after 3 seconds.

**Stop:** Ctrl-C. The head goes soft at once. Then type `restore`.

## 7. Switch modes from the keyboard

```bash
uv run python motion_tests/set_fsm.py --dry-run    # try the menu without a robot
uv run python motion_tests/set_fsm.py eth10
```

Type a mode's number, then type it again to confirm. A good order:

| Type | Mode | What you see |
|---|---|---|
| `1` | Damp | soft, the usual safe mode |
| `4` | Ready | it stiffens and stands |
| `601` | Walk 1 | it balances, and may step in place |
| `4` | Ready | |
| `d` | Damp | |

The menu offers more modes. We haven't tried them all, so leave those out of a demo.

**Ctrl-C does not stop the robot here.** It only quits the script, and the robot stays in its mode. Use damp on the
remote.

## Afterwards

| What | Do |
|---|---|
| Robot | damp, from the remote |
| Scripts | Ctrl-C, or `/quit` |
| Microphone | L1 + L2 until close interaction |

## If something goes wrong

| You see | Try |
|---|---|
| The robot hears nothing | The microphone is off: L1 + L2 until wake-up mode |
| It speaks too quietly | `say.py eth10 --volume 70 --text "test"` |
| The first answer is very slow | The model is still loading: ask again |
| `Failed to create CaptureSession` | Another program has the camera: see the first rule |
| `Failed to create FrameConsumer` | You used `ssh -X`: run `unset DISPLAY` and try again |
| `No rt/lowstate received` | Wrong network name: check `eth10` |
| `STOP (...)` | A safety stop. Find out why before you start again |
| The head moves the wrong way | Ctrl-C at once |
| `set_fsm.py` won't start | Unitree's control is still off: `restore` in demo 6's script, or use the remote |
| The mode number is accepted, but nothing changes | The robot refused it: pick another |
| The dashboard's gear row is red | The robot is in development mode. That's expected, not a fault |
