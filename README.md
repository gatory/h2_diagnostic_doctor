# H2 Diagnostic Doctor

H2 Diagnostic Doctor shows what a Unitree H2 humanoid robot is sensing and doing, live in a browser. It puts
function before decoration: enough information to understand the robot at a glance, and no more.

It also checks the robot's health. Twelve checks cover its data streams, joints, motors, hands, battery, motion
sensors and cameras, and each one reports pass, warn or fail. The limits come from Unitree's documentation where
it gives them, and otherwise from measurements on our own robot or values we chose.

![The dashboard's Home screen: the robot's current pose, battery and health](docs/images/dashboard_home.png)

**Who it's for**

- **Operating staff:** is the robot OK to use right now?
- **Researchers:** what is it sensing, and what happened during a run?

**What it can do**

- **Watch:** a 3D model that follows the real robot, with its joints, battery, hands and cameras
- **Check:** a health check, from the terminal or the dashboard
- **Record and replay:** save a run and look at it again without the robot
- **Discover:** list every input the robot offers
- **Interact:** set the speaker volume and light strip, or hold a conversation in English or Chinese

**Planned:** joint tests that move the robot, started by a person.

## How it fits together

```mermaid
flowchart LR
    robot["Unitree H2"] -- "DDS (the robot's network)" --> bridge["bridge/<br>Python, on the robot's Jetson Thor<br>reads, checks, records"]
    bridge -- "WebSocket, 30 times a second" --> dashboard["dashboard/<br>React, in any browser<br>shows"]
    dashboard -. "volume, light strip" .-> bridge
    recording["a recording"] -- "replay, no robot" --> bridge
```

- **The bridge** reads the robot's data and judges it. It can also run on a laptop to replay a recording.
- **The dashboard** only shows what the bridge sends. It never decides by itself whether something is wrong.

## Try it without a robot

You need Linux, `git`, `cmake`, a C compiler, [uv](https://docs.astral.sh/uv/) and Node.js. These steps were
tested in a fresh clone on Fedora with Node 26 (2026-12-16).

**1. Get the code.** The three folders must sit next to each other: the bridge looks for Unitree's SDK there.

```bash
mkdir Perseus && cd Perseus
git clone https://github.com/gatory/h2_diagnostic_doctor.git
git clone https://github.com/unitreerobotics/unitree_sdk2_python.git
git clone https://github.com/eclipse-cyclonedds/cyclonedds -b releases/0.10.x
```

**2. Build CycloneDDS**, the library that talks to the robot's network. Keep the `LIBDIR` option: without it the
bridge can't find the library on some systems ([why](docs/journal.md#a-fresh-setup-couldnt-find-cyclonedds)).

```bash
cd cyclonedds
cmake -B build -DCMAKE_INSTALL_PREFIX=install -DCMAKE_INSTALL_LIBDIR=lib
cmake --build build --target install
```

**3. Install the bridge and run its tests.**

```bash
cd ../h2_diagnostic_doctor/bridge
export CYCLONEDDS_HOME="$(realpath ../../cyclonedds/install)"   # needed while installing
uv sync
uv run pytest
```

**4. Install and start the dashboard.**

```bash
cd ../dashboard
npm ci
npm run dev
```

Open <http://localhost:5173/?bridge=ws://localhost:8765>. It says "Bridge offline" until the next step.

**5. Play the sample recording**, in a second terminal, from `h2_diagnostic_doctor/bridge/`:

```bash
uv run h2-doctor server replay ../docs/samples/h2_standing.jsonl.gz
```

The robot appears for 30 seconds, then the page goes back to "Bridge offline": the recording has ended. Run the
command again to see it again. The one warning is real: the battery was at 18%.

The health check works on the same file: `uv run h2-doctor checkup --replay ../docs/samples/h2_standing.jsonl.gz`

Without `?bridge=` in the address, the dashboard looks for the robot. To change that, open Settings and set
Bridge to **This computer**.

## With the robot

Run the bridge on the Thor and the dashboard on your computer. The commands are in the
[bridge README](bridge/README.md), and starting it at boot is in [deploy.md](docs/deploy.md).

## Safety

Watching, checking and recording never move the robot. The dashboard can only change the speaker volume and the
light strip. **These scripts do move it or change how it's controlled:**

| Script | What it does |
|---|---|
| `bridge/motion_tests/head_lowcmd.py` | moves the head |
| `bridge/motion_tests/set_fsm.py` | switches the robot's mode |
| `bridge/features/head_track/head_follow.py` | turns the head to follow a person |

Before running any of them:

1. **Read its section in the [bridge README](bridge/README.md#motion_tests-scripts-that-move-the-robot).**
2. **Hang the robot from the gantry, feet clear.** The head scripts switch off Unitree's balance control, so
   nothing holds the robot up.
3. **Have someone at the e-stop.**

Ctrl-C makes the head scripts go soft at once. It does **not** stop the robot in `set_fsm.py`: Unitree's
controller stays in charge there.

## Documentation

| Document | What's in it |
|---|---|
| [bridge/README.md](bridge/README.md) | every command, the code layout, the scripts |
| [dashboard/README.md](dashboard/README.md) | the layouts, the code layout, how the 3D view works |
| [docs/journal.md](docs/journal.md) | how the design grew, problems we hit and how we solved them |
| [docs/robot_findings.md](docs/robot_findings.md) | facts we learned about the H2 |
| [docs/README.md](docs/README.md) | the rest: cameras, voice, head tracking, running at boot |
