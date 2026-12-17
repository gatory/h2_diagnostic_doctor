<div align="center">

# The H2 bridge

**Reads the robot, checks its health, and sends both to your browser.**

<img src="../docs/images/design_8_diagnose.png" alt="The dashboard playing a recording: live readings on the left, the 3D robot with two warnings on its joints, and the health check's results" width="85%">

[Quick start](#quick-start) · [How it works](#how-it-works) · [Your first change](#your-first-change) · [Every command](../docs/CLI.md)

</div>

## Why there's a bridge

The H2 sends out hundreds of messages a second: joint angles, battery cells, tilt, finger pressure. They're raw
numbers, in a format a browser can't read, and nothing in them says whether the robot is OK.

The bridge sits in between. It's a Python program on the robot's computer that gives the numbers names, checks them,
and passes them on. Everything you see in the dashboard above came through it.

This page is for students new to the code. You need some Python, but no robotics and no robot.

## What it does

**Watch and record**

- Shows the robot's live data in the terminal: joints, hands, battery, motion sensors, cameras.
- Records a run to a file, and plays it back later as if the robot were there.

**Check**

- Runs twelve health checks, each ending in pass, warn, fail or "no data".
- Works on the live robot or on a recording, and saves a report.

**Serve the dashboard**

- Sends the robot's state and the check results to any connected browser, 30 times a second.
- Takes two commands back: speaker volume and light strip colour.

**Discover**

- Lists every input the robot offers, grouped by sense: sight, hearing, touch, balance and more.

## Quick start

Do the [one-time setup](../docs/SETUP.md#without-the-robot) first. Then, from `bridge/`:

```bash
uv run h2-doctor checkup --replay ../docs/samples/h2_standing.jsonl.gz
```

This plays 30 seconds recorded on the real robot and checks its health. You should see one warning, "Battery
charged": the battery was at 18% that day. [Below](#follow-one-number), we follow that 18% through the code.

> [!NOTE]
> A replay never connects to a robot, so you can't break anything with it.

## Words to know

**On the robot**

- **DDS**: the messaging system the H2's programs use to talk to each other over the network.
- **Topic**: a named stream of messages, like a channel. The battery's is `rt/lf/bmsstate`.
- **Thor**: the NVIDIA Jetson computer on the robot, where the bridge runs.
- **IMU**: a sensor that measures tilt and rotation.
- **FSM state**: the mode the robot is in, such as Damp, Ready or Walk.

**In our code**

- **Message**: one thing that arrived: a time, a topic, and the data as a plain dict.
- **Source**: where messages come from. Either the robot (`LiveSource`) or a recording (`ReplaySource`).
- **Poll**: asking the source, "what arrived since I last asked?"
- **Consumer**: anything that is handed the new messages after each poll.
- **Snapshot**: the robot's state at one moment, with readable names, e.g. `snap.battery.soc`.
- **Rule**: one health check. It looks at a Snapshot.
- **Finding**: a problem a rule found, such as "charge 18%".

## How it works

One loop does the work for watching, replaying, checking and serving:

```mermaid
flowchart LR
    robot["the robot<br>LiveSource"] --> loop
    file["a recording<br>ReplaySource"] --> loop
    loop["poll loop"] --> builder["1. SnapshotBuilder<br>raw messages to named values"]
    loop --> checkup["2. Checkup<br>runs the rules"]
    loop --> output["3. an output<br>e.g. send to the dashboard"]
    builder -. Snapshot .-> checkup
    builder -. Snapshot .-> output
    checkup -. findings .-> output
```

- **The source** hands out messages. The loop doesn't know whether they come from a robot or a file, which is why you
  can do most of the work on your own laptop.
- **The poll loop** takes the new messages and gives the same list to each consumer, in order.
- **The consumers** each do one job. The builder goes first, because the others read its Snapshot.

Most commands are different combinations of these pieces:

| Command | Source | Last step |
|---|---|---|
| `telemetry watch` | the robot | draw it in the terminal, and record it if asked |
| `telemetry replay` | a recording | draw it in the terminal |
| `checkup` | either | print and save a report |
| `server live` / `server replay` | the robot / a recording | send it to the dashboard |

`discovery` doesn't use the loop: it looks around once and lists what it finds.

### Follow one number

Here is what happens to the battery's 18%. Open each file as you go; paths are inside `src/h2_bridge/`.

**1. A message arrives.** The source hands out a `Message` on `rt/lf/bmsstate`. Its data is what the robot sent,
shortened here:

```python
{"soc": 18, "bmsvoltage": [57620, 57590, 0], "cell_vol": [3204, 3202, ..., 0, 0], ...}
```

`soc` means "state of charge". The voltages are in millivolts, and the zeros are unused slots.

**2. It gets readable names.** `read_battery()` in `parts_reader/power.py` turns that dict into a `Battery`, with
volts instead of millivolts and only the 18 real cells:

```python
Battery(soc=18, volts=57.62, cells=(3204, 3202, ...), ...)
```

`SnapshotBuilder` in `telemetry/snapshot.py` puts it in the Snapshot, next to the joints, hands and IMUs.

**3. A rule judges it.** `check_charge()` in `checkup/rules/power.py` compares `snap.battery.soc` with
`SOC_WARN = 20` from `checkup/limits.py`. 18 is below 20, so it reports a warning.

**4. It becomes a finding.** The engine, `checkup/engine.py`, decides when a problem counts and when it's over. Some
rules wait a moment first, so a warning doesn't flicker on and off. This one counts at once.

**5. It goes to the dashboard.** With `server`, `server/messages.py` puts the Snapshot and the findings into one JSON
message:

```json
{"snapshot": {"battery": {"soc": 18, "volts": 57.62}},
 "checkup": {"now": "warn", "findings": [{"rule": "charge", "message": "charge 18%", "limit": 20}]}}
```

The dashboard shows the warning. It never decides for itself that 18% is low.

<p align="center">
<img src="../docs/images/dashboard_diagnose.png" alt="The dashboard playing the sample recording: Checkup shows the warning charge 18%, and Telemetry shows the battery at 18%" width="75%">
<br><em>The end of the trip: "charge 18%" in Checkup. The panels have been rearranged since this picture.</em>
</p>

### Why it's built this way

These rules explain most of the code. Keep to them when you change something.

- **Facts and judgement stay apart.** A Snapshot says "18%", never "battery low". Only `checkup/` judges, so the
  terminal, the report and the dashboard always agree.
- **Each field is read in one place.** Only `parts_reader/` turns a raw robot message into Snapshot values.
  Recordings keep the raw data, so fixing a reader also fixes how old recordings look.
- **Time comes from the source.** Use the `now` you're given, never `time.time()`. In a replay, "now" is the
  moment in the recording.
- **We only judge what we understand.** The meaning of some fields isn't known, so no rule uses them.
- **Reading never changes the robot.** The only things `h2-doctor` can change are the speaker volume and the light
  strip, and both go through one file, `robot_commands.py`.
- **We skip the fastest topics.** Some send about 1,000 messages a second, too many for Python to keep up with. We
  use the robot's slower copies, whose names start with `rt/lf/`.

## Where the code lives

Start with the first four folders of `src/h2_bridge/`. They're the path you just followed.

| In `src/h2_bridge/` | What it's for |
|---|---|
| **`telemetry/`** | sources, the poll loop, recordings, the Snapshot |
| **`parts_reader/`** | raw message data to named values |
| **`checkup/`** | the rules, their limits, and the engine that runs them |
| **`server/`** | sends Snapshots and findings to the dashboard |
| `robot/` | facts about the H2: joint names and limits, error codes, modes |
| `cli/` | reads the command line, prints the results |
| `discovery/` | lists every input the robot offers |
| `control/` | handles the dashboard's commands |

<details>
<summary><b>The folders next to <code>src/</code></b></summary>

| Folder | What it's for |
|---|---|
| `tests/` | the tests; none of them need a robot |
| `camera_relay/` | a separate program that streams the robot's cameras |
| `features/` | separate scripts that give the robot an ability: [voice](features/voice/README.md), [vision](features/vision/README.md), [following a person](features/head_track/README.md) with its head |
| [`motion_tests/`](motion_tests/README.md) | separate scripts that **move the robot** or switch its mode |
| `deploy/` | files for starting everything when the robot boots |

</details>

## Your first change

Make a branch first: `git switch -c my-first-change`.

**Change a limit.** In `src/h2_bridge/checkup/limits.py`, set `SOC_WARN` to `15` and run the quick start command
again. "Battery charged" now passes, and so does the whole checkup. Put it back with
`git restore src/h2_bridge/checkup/limits.py`.

**Break a fake robot.** The tests use a made-up healthy robot (`tests/fakes.py`) and break one thing at a time. Find
`test_low_battery_warns_then_fails` in `tests/test_checkup.py`, change its numbers, and see when it fails:

```bash
uv run pytest tests/test_checkup.py
```

<details>
<summary><b>Ready for more? Write a rule</b></summary>

For practice, warn when the battery's health (`snap.battery.soh`, in %) is below 80. Paths are inside
`src/h2_bridge/`, except the test:

1. Add the limit to `checkup/limits.py`.
2. Write a `check_...(snap, memory)` function in `checkup/rules/power.py`. Use `check_charge` as a model.
3. Wrap it in a `Rule`, and add that to `RULES` in `checkup/rules/__init__.py`.
4. In `tests/test_checkup.py`, add a test that sets `soh` to 60 and expects a warning.

The 80 is made up for the exercise, so don't merge it. A real limit needs a source or a measurement.

</details>

Before you share any change, run all the tests: `uv run pytest` (270 tests, about 25 seconds).

## On the real robot

> [!WARNING]
> Don't run anything in `motion_tests/` or `features/head_track/` on your own. Those scripts can move the robot or
> switch off its balance control.

Read [Safety](../README.md#safety) first, and have someone with you who knows the robot. Then start with
`uv run h2-doctor telemetry watch` on the Thor: it only reads.

## Documentation

| I want to | Read |
|---|---|
| Look up a command | [Commands](../docs/CLI.md) |
| Look up a file | [Every file](#every-file) |
| Add a rule, a command or a kind of input | [Adding things](#adding-things) |
| See what data the robot has | [Data catalog](../docs/DATA_CATALOG.md) |
| Know the quirks of a sensor | [Sensors](../docs/SENSORS.md) |
| See problems we hit, and how we solved them | [Journal](../docs/JOURNAL.md) |
| Install it on the robot | [Deploy](../docs/DEPLOY.md) |
| Find something to work on | [Backlog](../docs/BACKLOG.md) |
| Work on the browser side | [Dashboard](../dashboard/README.md) |

## For reference

### Adding things

**A command group.** Create `cli/<group>_commands.py` with a `register(commands)` function and call it from `build_parser()` in `cli/root_parser.py`.

**A kind of input to discovery.** A module in `discovery/probes/` with `run(settings)` and `load(data)` (and `prepare(settings)` if it imports CycloneDDS or the SDK), its result dataclass at the top, one line in `PROBES`, and one entry in `_LISTS` in `cli/discovery_commands.py` with its table. For it to show in the catalog too: a kind in `robot/inputs.py` (`KINDS`), its check in `discovery/catalog.py` (`_check`), and its inputs in `INPUT_GROUPS`. A new input of a kind that exists is one line in `INPUT_GROUPS`.

**A checkup rule.** Write a `check(snapshot, memory)` function returning `Observation`s (or None when its inputs aren't there), wrap it in a `Rule` with its hold/clear times, put its thresholds in `checkup/limits.py`, add it to `RULES`, and add a scenario test in `tests/test_checkup.py`.

### Every file

<details>
<summary><b>What each file in <code>src/h2_bridge/</code> is for</b></summary>

```
src/h2_bridge/
  cli/root_parser.py         # root parser + global options; registers each group
  cli/common.py              # what more than one group uses: argparse types, --relay, newest recording, poller warnings
  cli/discovery_commands.py  # `discovery` (scan, show)  ->  calls h2_bridge.discovery
  cli/discovery_tables.py    # rich tables those commands print (one per kind of row)
  cli/telemetry_commands.py  # `telemetry` commands  ->  calls h2_bridge.telemetry
  cli/telemetry_sensors.py   # `telemetry microphone` / `cameras`; what they draw is in telemetry_sensors_tables.py
  cli/telemetry_tables.py    # the live dashboard those commands draw (from a Snapshot + checkup's verdicts)
  cli/checkup_commands.py    # `checkup`  ->  calls h2_bridge.checkup
  cli/checkup_tables.py      # the report table it prints
  cli/server_commands.py     # `server`  ->  runs the poll loop with h2_bridge.server
  discovery/        # discovery logic (no argparse):
                    #   models.py   = what's shared: Scan, ScanSettings, Probe, Snapshot (DDS facts), Interfaces
                    #   probes/     = one per kind of input, each Probe(name, run, load, prepare); PROBES in __init__.py
                    #     dds.py         = listens to DDS discovery -> Snapshot (the only code reading it)
                    #     getters.py     = each allowlisted getter asked once -> GetterScan
                    #     cameras.py     = the relay's /cameras + /health, the Thor's video devices -> CameraScan
                    #     microphones.py = PC1's multicast stream, packets counted -> MicScan
                    #   scan.py       = run_scan(): the picked probes side by side (prepare on the main thread first)
                    #   scan_files.py = Scan <-> JSON in outputs/discovery/ (old bare snapshots load as DDS only)
                    #   interfaces.py = views of a Snapshot: topics, services, actions (list_interfaces), participants
                    #   catalog.py    = robot/inputs.py checked against one scan: seen?, state, how to reach it
  telemetry/        # telemetry logic (no argparse):
                    #   models.py   = TopicSpec (a topic we read) and Message (one received message)
                    #   constants.py = fixed values more than one file uses: topic names, the poll interval
                    #   core_topics.py = CORE_TOPICS (SDK class, expected Hz)
                    #   microphone/ = sound_level.py (how loud it is), listen_page.py + .html (the page to listen on)
                    #   sources/base_source.py = Source (the shared interface) and TopicError
                    #   sources/live_source.py = LiveSource: the robot over DDS (the only telemetry module that touches DDS)
                    #   sources/pollers/live_pollers.py = live_pollers(): which pollers a live source runs
                    #   sources/pollers/periodic.py = PeriodicPoller: the one poller thread, runs a round every every_s
                    #   sources/pollers/fsm.py = FsmRound: the FSM state ~1 Hz (messages on h2doctor/fsm)
                    #   sources/pollers/cameras.py = CameraRound: the camera relay's health every 5 s (h2doctor/cameras)
                    #   sources/pollers/microphone.py = MicRound: how loud the microphone is, every 0.5 s (h2doctor/microphone)
                    #   sources/replay_source.py = ReplaySource: a recording, at its original pace or stepped (step_s per poll)
                    #   recording_format.py = the .jsonl.gz format: RecordingWriter, RecordingReader
                    #   rate_meter.py = RateMeter (recent and average rates), latest()
                    #   poll_loop.py = run(source, consumers): the one poll loop (Ctrl-C flag, duration on the source's clock)
                    #   snapshot.py = SnapshotBuilder (a consumer) -> Snapshot: the parts below + topic rates
  parts_reader/     # raw message data -> named values, one module per part (no DDS, no clock):
                    #   imu, body, remote, hands, power, fsm, cameras, microphone; each a dataclass + read_*()
  checkup/          # health checks (no argparse, no rich, no DDS):
                    #   models.py  = Status, Observation, Rule, Finding
                    #   rules/     = the rules, by area (topics, joints, power, imus, cameras); RULES in rules/__init__.py
                    #   limits.py  = the numbers the rules compare with
                    #   engine.py  = Checkup (a consumer): runs the rules each poll, keeps track of what's wrong
                    #   report.py  = the report as data, saving it to outputs/checkup/, exit codes
  server/           # the WebSocket server (no argparse, no rich, no DDS):
                    #   messages.py  = Snapshot + checkup + controls -> one JSON message (the API contract, PROTOCOL)
                    #   ws_server.py = WebSocketServer: asyncio in its own thread, publish() from any thread, newest wins
                    #   publisher.py = SnapshotPublisher (a consumer): one message per poll, skipped with no clients
  control/          # the dashboard's commands, in layers (WebSocket only):
                    #   requests.py = the message format; service.py = one at a time
                    #   log.py = one line per command in outputs/commands/
                    #   desk.py = CommandDesk: puts them together; setup.py = builds the desk for `server live`
  robot/            # robot facts, plain data (no telemetry imports):
                    #   joints.py  = body and hand slots -> joint names and limits
                    #   sensors.py = battery cells, main board temperatures, IMUs, microphone stream, Thor video devices
                    #   motors.py  = motorstate error bits (decode_motorstate)
                    #   remote.py  = the 40-byte wireless_remote -> buttons and sticks (decode_remote)
                    #   fsm.py     = FSM ids of the five gears (GEARS, GEAR_LABELS, gear_of), MOTION_CLIP_IDS
                    #   inputs.py  = the inputs worth building on, by sense (INPUT_GROUPS), for the catalog
  robot_queries.py  # query-only Unitree service calls (RobotQueries.ask, allowlist in QUERIES, SERVICE_NAMES)
  robot_commands.py # the harmless commands (set_volume, set_led), only for control/
  dds_setup.py      # shared DDS setup (init_dds, thread-safe; make_participant); applies sdk_fixes first
  sdk_fixes.py      # fixes for unitree_sdk2py bugs, in our process only (docs/JOURNAL.md)
  utils/            # small shared helpers (no DDS, no argparse):
                    #   msg_to_dict.py = SDK message -> plain dict (msg_to_dict)
                    #   multicast.py = receive a UDP multicast stream (the microphone)
                    #   output_paths.py = paths for saved files (outputs/<group>/<date>/...)
                    #   sdk_type_lookup.py = DDS type name -> SDK class (lookup_type)
  constants.py      # fixed values that more than one part of the bridge uses (RELAY_URL)
```

</details>

<details>
<summary><b>What each test file covers</b></summary>

`tests/fakes.py` makes healthy fake core-topic messages and a `FakeSource` that steps its clock; each scenario in `tests/test_checkup.py` injects one fault (a topic stopping, a NaN joint, a frozen joint, a bad cell...) and checks that exactly the right rule reports it. `tests/test_telemetry.py` covers the rate meter, the recording format, the replay clock, the poll loop and the snapshot; `tests/test_server.py` the message format and the WebSocket server; `tests/test_robot_queries.py` the query allowlist and the gears' FSM ids, with fake SDK clients; `tests/test_fsm.py` the FSM poller (a scripted fake robot), the live source's inbox, the snapshot's `Fsm`, recording and replay, and the server message; `tests/test_msg_to_dict.py` the message conversion and `Message`'s lazy `.data`. `tests/test_interfaces.py` sorting a scan into topics, services and actions; `tests/test_probes.py` the probes, the scan and its file format; `tests/test_pollers.py` the poller thread and rounds; `tests/test_cameras.py` the camera poller and rule; `tests/test_control.py` and `tests/test_commands.py` the command path.

</details>
