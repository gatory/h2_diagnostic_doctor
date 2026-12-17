# The H2 Doctor

![The dashboard's Home screen: the 3D robot in its current pose, the battery at 18% and one warning](docs/images/dashboard_home.png)

## Overview

The H2 Doctor is a custom diagnostic dashboard that helps operators and researchers spot potential problems or
calibration issues in the robot's incoming data. In this deployment, the dashboard was tested with a Unitree H2 
humanoid with Dex5 hands. It renders the robot as a live 3D model and displays its incoming data in real time. 
Runs can also be recorded, so any runs that caused an issue can be reviewed later.

## How it works

```mermaid
flowchart LR
    robot["Unitree H2"] -- "DDS (the robot's network)" --> bridge["bridge/<br>Python<br>reads, checks, records"]
    bridge -- "WebSocket, 30 times a second" --> dashboard["dashboard/<br>React, in any browser<br>shows"]
    dashboard -. "volume, light strip" .-> bridge
    recording["a recording"] -- "replay, no robot" --> bridge
```

The project is separated into two halves:

- **[The bridge](bridge/README.md)** is a Python program that acts as the server. It runs on the robot's computer, a
  Jetson Thor, where it reads the robot's data and checks it for problems. Twelve checks cover the data streams,
  joints, motors, hands, battery, motion sensors and cameras.
    - It can also be run on another computer to replay recordings.
- **[The dashboard](dashboard/README.md)** is a web page that acts as the client. It displays the data the bridge
  sends.

## Getting Started

The bridge reads messages from the robot or from a recording, checks them, and streams the result to the dashboard 30
times a second. Live data and recordings use the same runtime, so you can try everything without a robot. The bridge is
written in Python and the dashboard in TypeScript with React. Head tracking, voice and vision are optional and run as
separate scripts.

Follow the [setup guide](docs/SETUP.md) to install everything. After that, this is all it takes.

**Without the robot:** start the dashboard,

```bash
cd h2_diagnostic_doctor/dashboard
npm run dev
```

open <http://localhost:5173/?bridge=ws://localhost:8765>, and play the sample recording in a second terminal:

```bash
cd h2_diagnostic_doctor/bridge
uv run h2-doctor server replay ../docs/samples/h2_standing.jsonl.gz
```

The recording lasts 30 seconds. Run the command again to replay it.

**With the robot:** read [Safety](#safety) first. The bridge already runs on our robot, so start the dashboard and open
<http://localhost:5173>. The [setup guide](docs/SETUP.md#with-the-robot) has the details.

Then learn [how to use the dashboard](dashboard/README.md#using-it).

## Safety

Watching, checking and recording never move the robot. The dashboard can only change the speaker volume and the
light strip. **These scripts do move it or change how it's controlled:**

| Script | What it does |
|---|---|
| `bridge/motion_tests/head_lowcmd.py` | moves the head |
| `bridge/motion_tests/set_fsm.py` | switches the robot's mode |
| `bridge/features/head_track/head_follow.py` | turns the head to follow a person |

Before running any of them:

1. **Read about it first:** [the motion scripts](bridge/motion_tests/README.md), or
   [head tracking](bridge/features/head_track/README.md).
2. **Hang the robot from the gantry, feet clear.** The head scripts switch off Unitree's balance control, so
   nothing holds the robot up.
3. **Have someone at the e-stop.**

Ctrl-C makes the head scripts go soft at once. It does **not** stop the robot in `set_fsm.py`: Unitree's
controller stays in charge there.

## Read More

**New here?** Go in this order: [set it up](docs/SETUP.md), [use the dashboard](dashboard/README.md#using-it), then read
[how the bridge works](bridge/README.md) and make a first change.

| Document | What's in it |
|---|---|
| [SETUP.md](docs/SETUP.md) | install it, with and without the robot |
| [Dashboard](dashboard/README.md) | how to use it, and how its code is organized |
| [Bridge](bridge/README.md) | how it works, for someone new to the code |
| [CLI.md](docs/CLI.md) | every command |
| [SENSORS.md](docs/SENSORS.md) | what to watch out for in each sensor's data |
| [BACKLOG.md](docs/BACKLOG.md) | open work, with good first tasks |
| [JOURNAL.md](docs/JOURNAL.md) | how the design grew, problems we hit and how we solved them |
| [All documents](docs/README.md) | the rest: demos, cameras, voice, head tracking, starting at boot |
