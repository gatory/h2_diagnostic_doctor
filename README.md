# The H2 Doctor

![The dashboard's Home screen: the 3D robot in its current pose, the battery at 18% and one warning](docs/images/dashboard_home.png)

## Overview

The H2 Doctor is a custom diagnostic dashboard that gives operators a closer look at the data coming from a humanoid
robot. This deployment supports the Unitree H2 with Dex5 hands. It shows the robot as a live 3D model in the browser,
along with its joints, hands, battery, motion sensors and cameras. It also checks the robot's health. Twelve checks run on the incoming data, and any problem shows up as a warning or
failure, tagged on the 3D model where it belongs to a body part. A run can be recorded and replayed later without the
robot, so researchers can go back to what happened. From the dashboard, operators can also set the robot's speaker volume and light strip. Nothing in the dashboard moves
the robot. Joint tests that do, started by a person, are planned.

## How it works

```mermaid
flowchart LR
    robot["Unitree H2"] -- "DDS (the robot's network)" --> bridge["bridge/<br>Python, on the robot's Jetson Thor<br>reads, checks, records"]
    bridge -- "WebSocket, 30 times a second" --> dashboard["dashboard/<br>React, in any browser<br>shows"]
    dashboard -. "volume, light strip" .-> bridge
    recording["a recording"] -- "replay, no robot" --> bridge
```

The project has two halves:

- **[The bridge](bridge/README.md)** is a Python program on the robot's computer, a Jetson Thor. It reads the robot's
  data and judges it. It also runs on a laptop, to replay a recording.
- **[The dashboard](dashboard/README.md)** is a web page. It only shows what the bridge sends, and never decides by
  itself whether something is wrong.

The limits for the health checks come from Unitree's documentation where it gives them, and otherwise from
measurements on our own robot or values we chose.

## Getting Started

### Try it without a robot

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

### With the robot

Run the bridge on the Thor and the dashboard on your computer. The commands are in the
[bridge reference](docs/bridge_reference.md), and [deploy.md](docs/deploy.md) covers starting it at boot.

## Safety

Watching, checking and recording never move the robot. The dashboard can only change the speaker volume and the
light strip. **These scripts do move it or change how it's controlled:**

| Script | What it does |
|---|---|
| `bridge/motion_tests/head_lowcmd.py` | moves the head |
| `bridge/motion_tests/set_fsm.py` | switches the robot's mode |
| `bridge/features/head_track/head_follow.py` | turns the head to follow a person |

Before running any of them:

1. **Read its section in the [bridge reference](docs/bridge_reference.md#motion_tests-scripts-that-move-the-robot).**
2. **Hang the robot from the gantry, feet clear.** The head scripts switch off Unitree's balance control, so
   nothing holds the robot up.
3. **Have someone at the e-stop.**

Ctrl-C makes the head scripts go soft at once. It does **not** stop the robot in `set_fsm.py`: Unitree's
controller stays in charge there.

## Read More

New to the code? Start with the [bridge guide](bridge/README.md): it explains how the bridge works and gives you a
first change to make.

| Document | What's in it |
|---|---|
| [Bridge guide](bridge/README.md) | how the bridge works, for someone new |
| [Bridge reference](docs/bridge_reference.md) | every command, the code layout, the scripts |
| [Dashboard](dashboard/README.md) | the layouts, the code layout, how the 3D view works |
| [Data catalog](docs/data_catalog.md) | every input the robot gives us, and how to read it |
| [Robot findings](docs/robot_findings.md) | facts we learned about the H2 |
| [Journal](docs/journal.md) | how the design grew, problems we hit and how we solved them |
| [All documents](docs/README.md) | the rest: cameras, voice, head tracking, starting at boot |
