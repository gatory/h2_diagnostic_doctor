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
    robot["Unitree H2"] -- "DDS (the robot's network)" --> bridge["bridge/<br>Python, on the robot's Jetson Thor<br>reads, checks, records"]
    bridge -- "WebSocket, 30 times a second" --> dashboard["dashboard/<br>React, in any browser<br>shows"]
    dashboard -. "volume, light strip" .-> bridge
    recording["a recording"] -- "replay, no robot" --> bridge
```

The project is separated in two halves:

- **[The bridge](bridge/README.md)** is a Python program that acts as the server. It runs on the robot's computer, a
  Jetson Thor, where it reads the robot's data and checks it for problems.
    - It may also be ran on an independent computer to replay recordings.
- **[The dashboard](dashboard/README.md)** is a web page that acts as the client. It is solely responsible for rendering
 the data in which a bridge is producing.

## Getting Started

The bridge reads messages from the robot or from a recording, checks them, and streams the result to the dashboard 30
times a second. Live data and recordings use the same runtime, so you can try everything without a robot. The bridge is
written in Python and the dashboard in TypeScript with React. Head tracking, voice and vision are optional and run as
separate scripts.

Follow the [setup guide](docs/setup.md) to install the dependencies. Then start the bridge with the sample recording:

```bash
cd h2_diagnostic_doctor/bridge
uv run h2-doctor server replay ../docs/samples/h2_standing.jsonl.gz
```

And the dashboard, in a second terminal:

```bash
cd h2_diagnostic_doctor/dashboard
npm run dev
```

Open <http://localhost:5173/?bridge=ws://localhost:8765> to see the robot. The recording lasts 30 seconds; run the first
command again to replay it.

To use a real robot, read [Safety](#safety) first, then follow the [deployment guide](docs/deploy.md).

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
