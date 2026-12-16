# Data catalog

Every input the H2 gives us, grouped by sense, and where to read it.

## See it on the robot

```bash
cd bridge
uv run h2-doctor discovery                     # listen 10 s, show every input: seen or not
uv run h2-doctor discovery --save              # same, and save the scan
uv run h2-doctor discovery show                # newest saved scan, anywhere (no robot)
uv run h2-doctor discovery --all               # also the raw lists: topics, services, getters, ...
```

Columns: **Seen** (yes / no / `-` = not in this scan), **State** (e.g. "sent (1 writer)", "ok, 34 fps"), **How to reach it** (DDS name and type; "not in the Python SDK" means no Python class for it).

Some fields' units aren't confirmed: see the `?` tags in the dashboard's Telemetry tab, and [robot_findings.md](robot_findings.md).

The list is `bridge/src/h2_bridge/robot/inputs.py`. Not everything the scan sees is in it; the rest is counted at the bottom and shown by `--topics` / `--services`.

## Terms

- **Topic:** a stream of DDS messages, e.g. `/lf/lowstate` (`rt/lf/lowstate` on the wire).
- **Field:** one part of a topic's message, e.g. `imu_state` in `/lf/lowstate`.
- **Service:** a program that answers requests, e.g. `/api/voice`.
- **Getter:** one read-only request to a service, e.g. `GetVolume`.
- **Relay:** `bridge/camera_relay/relay.py`, serves the cameras as MJPEG over HTTP (port 8090).

## Sight

| Input | Read it with | More |
|---|---|---|
| Head eyes `head/0`, `head/1` | relay: `http://<thor>:8090/head/0` | [cameras.md](cameras.md) |
| Wrists `wrist/0`, `wrist/1` | relay: `http://<thor>:8090/wrist/0` | [cameras.md](cameras.md) |

The relay needs the camera bring-up after each boot ([cameras.md](cameras.md)).

## Hearing

| Input | Read it with | More |
|---|---|---|
| Microphone, 16 kHz mono | UDP multicast `239.168.123.161:5555`; `features/voice/listen.py eth10 --mic` | [voice.md](voice.md) |
| Recognised speech | topic `/audio_msg` | [voice.md](voice.md) |

No packets in close interaction mode (remote L1+L2 switches).

## Touch

| Input | Read it with | More |
|---|---|---|
| Hand pressure pads | topics `/dex5/left/state`, `/dex5/right/state`; `parts/hands.py` | [robot_findings.md](robot_findings.md) |

## Balance

| Input | Read it with | More |
|---|---|---|
| Pelvis IMU | `/lf/lowstate` → `imu_state`; `parts/imu.py` | [robot_findings.md](robot_findings.md) |
| Torso IMU | topic `/lf/secondary_imu`; `parts/imu.py` | [robot_findings.md](robot_findings.md) |
| `/dog_imu_raw` | not in the Python SDK; unconfirmed | |

## Proprioception

| Input | Read it with | More |
|---|---|---|
| Joints (angle, speed, torque) | `/lf/lowstate` → `motor_state`; `parts/body.py`, `robot/joints.py` | [robot_findings.md](robot_findings.md) |
| Full-rate body state | topic `/lowstate` (heavy: not in telemetry) | |

## Interoception

| Input | Read it with | More |
|---|---|---|
| Battery | topic `/lf/bmsstate`; `parts/power.py` | [robot_findings.md](robot_findings.md) |
| Main board | topic `/lf/mainboardstate`; `parts/power.py` | [robot_findings.md](robot_findings.md) |
| Current mode, every mode | getters `fsm_id`, `available_fsms` (`robot_queries.py`); `discovery --modes` | [robot_findings.md](robot_findings.md) |
| Which controller is in charge | getter `motion_mode` | |

The mode getters don't answer in development mode (`/api/sport` stops).

## Remote control

| Input | Read it with | More |
|---|---|---|
| Buttons and sticks | `/lf/lowstate` → `wireless_remote`; `robot/remote.py` | [robot_findings.md](robot_findings.md) |
| `/wirelesscontroller` | topic | |

## Space

| Input | Read it with | More |
|---|---|---|
| Mapping point cloud | topic `/point_in_map` | [robot_findings.md](robot_findings.md) |

No raw lidar on DDS so far.

## Outputs

| Output | Set it with | More |
|---|---|---|
| Speaker volume | `set_volume` (`robot_commands.py`), dashboard Features tab | [voice.md](voice.md) |
| Light strip colour | `set_led` (`robot_commands.py`), dashboard Features tab | [voice.md](voice.md) |
| Speech, own audio | `features/voice/say.py`; a whole conversation: `features/socialize/run.py` | [voice.md](voice.md) |

## Adding an input

One line in `INPUT_GROUPS` (`robot/inputs.py`). A new kind of input also needs a probe: see "To add a kind of input to discovery" in [bridge/README.md](../bridge/README.md).
