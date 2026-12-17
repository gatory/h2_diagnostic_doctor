# Journal

How the project got here: how the design grew, the problems that cost us time, and why some code is the way it is. Facts about the robot live in
[SENSORS.md](SENSORS.md); this is the story behind them.

**Adding a problem:** only if it cost real time or would catch the next person out. Copy this:

```markdown
### What went wrong, in a few words

*Date*

- **Problem:** what we saw
- **What we tried:** including what didn't work
- **Cause:**
- **Fix:**
- **Lesson:** what to do differently next time
```

Parts marked **To fill in** need someone who was there.

## Design: how the dashboard grew

### 1. The robot in the middle (2026-11-25)

![A white page with the 3D robot and five labels pointing at its body](images/design_1_first_model.png)

The first version put the H2's 3D model in the centre, with labels on the body parts they describe. The numbers
were sample data. The labels already overlapped at the hands and battery.

> **To fill in:** why start from the robot, and not from a table of numbers?

### 2. Dark, with a side panel (2026-11-25)

![The robot on a dark floor, with a Metrics panel beside it](images/design_2_metrics_panel.png)

The same day: a dark studio, and a Metrics panel beside the robot. Still sample data.

### 3. The sketch (2026-11-27)

![A hand-drawn Home screen with yellow notes around it](images/design_3_home_sketch.png)

A drawing of what Home should be. Most of it is in the dashboard today:

| In the sketch | Today |
|---|---|
| The robot's state, top left | the gear row: Z, D, R, W1, W2 |
| "All System Ready", after a 10-second loading or preflight indicator | checkup's verdict, after a 10-second preflight |
| Warnings pointing at the joint | tags on the 3D robot |
| Click an error to zoom in on the joint | the camera moves to it |
| Fly in through fog when the page loads | built |
| On a gantry in zero torque mode | built (step 5) |
| Buttons for Home, Telemetry, Replays, Checkup | became layouts (step 7) |

### 4. Home, with real data (2026-11-27)

![The robot leaning with one leg raised, and two warnings on its body](images/design_4_home_screen.png)

Later that day the sketch was running on a replayed recording, with two warnings from checkup on the body. The
long text squeezed the tags into narrow columns.

A rule from this time still holds: **the dashboard never judges a value.** Pass, warn and fail come from checkup
in the bridge.

### 5. The gantry (2026-12-04)

![The robot hanging from a gantry in the light theme, with "All checks passing"](images/design_5_gantry.png)

The scene now shows the robot's situation: hanging from a gantry in zero torque, standing on the floor when it's
ready or walking. "Damp" was the hard one, because it's both the step before standing up **and** the emergency
stop. So once the robot has stood on its own, damp keeps it on the floor, and only zero torque brings the gantry
back. The rules are at the top of `dashboard/src/robot/stage.ts`.

### 6. Telemetry, drawn instead of listed (2026-12-07)

![The Telemetry panel, with topic rates and every joint drawn in its range](images/design_6_telemetry.png)

Every value the robot sends, drawn: each joint is a dot inside its range, so an odd one stands out. The marks
have no colour of their own. Green, amber and red appear only when checkup found something, like the missing right
hand here.

### 7. Layouts (2026-12-14)

![The Diagnose layout: Checkup beside the robot, Telemetry underneath](images/dashboard_diagnose.png)

The tabs became layouts. Each one answers a question, such as "something's wrong: what, and where?" (Diagnose) or
"it's walking: what's ahead?" (Drive), and puts the views for it side by side. Panes can be resized, an idea that
came from Foxglove.

**Why not tabs:** only one could be open at a time, so you couldn't see a warning and the numbers behind it
together. The cameras floated on top in a window, as a grid we didn't like.

**Why not Foxglove itself:** we tried it on 2026-11-30, so as not to rebuild something that exists. It received our
data, but out of the box it showed raw values, and the 3D robot appeared in pieces and didn't move. Showing
checkup's verdicts would have needed our own extension, so on 2026-12-04 we kept our dashboard and borrowed ideas.

### 8. Diagnose, rearranged (2026-12-17)

![The new Diagnose layout: Telemetry on the left, the robot over Checkup on the right](images/design_8_diagnose.png)

Telemetry has the most to show, but it sat in the bottom half, so only its first rows were visible. Checkup is
short and doesn't need much room. So Telemetry now has the left side at full height, and Checkup sits under the
robot, where its messages are next to the tags that point at the joints.

We played a recording at two screen sizes to pick the width. At 58%, the joint tables didn't quite fit on a smaller
screen (1440 pixels wide). At 62% they do.

## Problems and how we solved them

### `arm_sdk` moved the arms but not the head

*2026-11-26*

- **Problem:** we ran Unitree's own arm example. The arms followed it, and the head didn't move at all.
- **What we tried:** we ran it twice and recorded it, then compared what the head was told with what it did. Told
  to turn 20°, it stayed where it was. Its torque didn't react either, so it wasn't being blocked.
- **Cause:** the command was ignored: `arm_sdk` didn't control the head in the mode we tested. We don't know
  whether another mode allows it.
- **Fix:** the head moves through low-level commands (`rt/lowcmd`) instead. That switches off Unitree's balance
  control, so it's for the gantry only.
- **Lesson:** look at the torque as well as the position. It tells "blocked" from "ignored".

<details>
<summary><b>The measurements</b></summary>

Unitree's own `example/h2/high_level/h2_arm_sdk_dds_example.py` (unitree_sdk2_python `814556d`), run twice on the robot, in FSM 4 (probably; the example only accepts 4 or 703). Recording: `outputs/telemetry/2026-11-26/armsdk_example_152442_eth10.jsonl.gz`.

- **The arms follow the example's stages**, short of each target as a stiffness-only command against gravity would: "zero posture" brings the elbows to 0.14-0.15 rad (target 0); "lift" gives shoulder roll ±0.27 (target ±0.35) and elbows 0.62-0.72 (target 0.52). Afterwards Unitree's controller puts them back to rest (elbows ~1.0).
- **The head doesn't move at all.** Commanded to pitch 15° (0.262 rad) and yaw 20° (0.349 rad) with kp 30, it stayed at pitch 0.052-0.062 and yaw 0.004-0.006 the whole time. Its torque didn't react either (pitch drifted slowly from -1.88 to -1.58, yaw -0.22 to -0.16, unrelated to the stages), while a kp of 30 pulling 0.2 rad would show about 6. **So the command wasn't resisted: it was ignored.** Head motors stayed in mode 1 throughout.
- Nothing else was disturbed: the legs and waist held still (L_knee 0.568-0.575, waist_yaw within ±0.006), no motor error bits, no dropped messages, `mode_pr` 0 throughout; checkup passed.
- **Setup notes:** the example needs the SDK's CRC library, which a built (non-editable) install of `unitree_sdk2py` leaves out (its `setup.py` has no `package_data`); on the Jetson the bridge's environment installs the SDK editable for that. FSM 0 refuses `arm_sdk` (the example checks first).
- *Open:* does FSM 703 hand the head to `arm_sdk`? Do Unitree's docs list which joints `arm_sdk` covers? The SDK's `LocoClient` has no head or gaze call.

</details>

### Warnings showed up late

*2026-11-26*

- **Problem:** on the robot, checkup's warnings appeared noticeably late. In our first prototype they were almost
  instant.
- **Cause:** two delays added up. Most rules waited up to a few seconds before believing a problem, so warnings
  wouldn't flicker. And the loop slept 0.25 s and *then* drew the screen, so every round took longer than planned.
- **Fix:** every rule but one now reports at once. Flicker is prevented another way: a warning stays on until the value is clearly
  back on the good side. The loop sleeps only for the time that's left.
- **Lesson:** a margin stops flicker without making anyone wait. Include the work itself when you time a loop.
- **More:** `bridge/src/h2_bridge/checkup/rules/grading.py`

### The hip limits in the spec were wrong for our robot

*2026-11-27*

- **Problem:** we wanted to know whether the joint limits from the spec match the real robot.
- **What we tried:** we pushed each leg by hand to its stops, held it there, and recorded it.
- **Cause:** the hip roll joints really stop at -0.59 and 2.08 rad. The spec says -0.47 and 2.17. Left and right
  mirrored each other almost exactly, which is what a real stop looks like.
- **Fix:** we use the measured limits for hip roll, and the measurement is in [SENSORS.md](SENSORS.md#body-joints).
- **Still open:** the left knee went slightly past its spec limit, and the right hip yaw stopped well short of its
  own. We left both alone until they're measured again.
- **Lesson:** a spec is a starting point. When you replace one of its numbers, write down where yours came from, or
  someone will "correct" it back.
- **More:** the note at the top of `bridge/src/h2_bridge/robot/joints.py`

### PyTorch wouldn't run on the Thor

*2026-11-30*

- **Problem:** the person detector (YOLO) needs PyTorch on the Thor's graphics chip, and we couldn't get it to load.
- **What we tried:** a virtual environment. First OpenCV crashed, because it needs NumPy 1 and found NumPy 2.
  Installing PyTorch brought NumPy 2 back. With that fixed, PyTorch itself was missing one of NVIDIA's libraries.
- **Cause:** the Thor is new, and its packages are built against particular versions of each other.
- **Fix:** NVIDIA's ready-made PyTorch container, where the versions already match. Only the detector runs in it; the
  camera and the robot control stay outside. It finds a person in about 12 ms per picture.
- **Watch out:** installing YOLO in the container upgraded NumPy again. We had to pin `numpy<2` there too.
- **Lesson:** on a new board, start from the maker's container. Check versions again after *every* install.
- **More:** [HEAD_TRACKING_RUNBOOK.md](HEAD_TRACKING_RUNBOOK.md)

### Choppy microphone recordings

*2026-12-01*

- **Problem:** speech in our recordings from the robot's microphone wasn't clear.
- **What we tried:** speech recognition was also getting longer sentences wrong, so the microphone itself could have
  been bad. The network capture settled it: it showed 5120-byte packets, more than our script read.
- **Cause:** the robot sends its sound in packets of 5120 bytes. Our script read at most 4096 bytes of each, so
  the end of every packet was lost: a fifth of the sound.
- **Fix:** a receive buffer larger than any packet.
- **Not the cause of the recognition mistakes:** the robot recognises speech from its own copy of the sound.
- **Lesson:** a too-small buffer gives no error here, only missing data. Measure the packet size first. Don't copy
  the 2048 in Unitree's C++ example.
- **More:** [VOICE.md](VOICE.md#what-we-measured-wake-up-mode)


### The bridge used 40% of a processor core while nobody was watching

*Found 2026-11-30, fixed 2026-12-02*

- **Problem:** the bridge runs on the robot all the time. Even with no dashboard open, it kept 40% of one processor
  core busy.
- **What we tried:**
  - We measured first: 60 seconds after a reboot, with nothing connected. That ruled out the dashboard as the cause.
  - We looked inside with a profiler (py-spy), which shows where a running program spends its time. About half went
    into one small function, `msg_to_dict`, which turns the robot's messages into plain Python data.
  - Our first idea was to remember each message's field names. The profile showed that would save only about 3% of a
    core, so we changed the plan before writing it.
- **Cause:** the robot sends about 280 messages a second, full of long lists of numbers. We made one function call
  **per number**, and we converted every message, although the bridge reads only the newest of each kind.
- **Fix:** two changes, measured one at a time:

  | Step | Idle CPU, of one core |
  |---|---|
  | Before | 40.0% |
  | Copy a list of plain numbers in one step (`7bd2cac`) | 27.8% |
  | Convert a message only when something reads it (`e685de0`) | 22.8% |

- **Where we stopped:** about 11% is CycloneDDS receiving the data, which we can't avoid while listening. We dropped
  our first goal of 5%. Checking less often when nobody watches would save more, but adds too many moving parts.
- **Since then:** 24.2% on 2026-12-03, now also asking the robot for its mode, and about 34.5% with a dashboard open.
- **Lesson:** measure before you fix, and change one thing at a time. The obvious fix was the wrong one.
- **More:** [DEPLOY.md](DEPLOY.md) has the command to measure it again

### The robot's mode disappeared from the dashboard

*2026-12-02*

- **Problem:** the dashboard worked, then we ran a `discovery` command, and the robot's mode turned red and unknown.
- **What we tried:** we first blamed the command, because the dashboard broke right after it. Nothing in the code
  could explain that.
- **Cause:** the robot was in development mode. Unitree's walking controller is off there, and it's the program that
  answers "which mode are you in?". The command was a coincidence.
- **Fix:** nothing was broken. The dashboard and `telemetry watch` now say that there's no walking controller to ask,
  instead of showing a general error.
- **Lesson:** "it broke right after I did X" doesn't prove X did it. Check which mode the robot is in first.
- **More:** [SENSORS.md](SENSORS.md#robot-mode-fsm)

### The boot service kept restarting

*2026-12-02 and 2026-12-14*

- **Problem:** twice, the bridge's boot service failed to start and restarted over and over.
- **Cause, the first time:** it ran from the same folder we use for experiments. That folder was on an old branch
  that didn't have the `server` command yet.
- **Cause, the second time:** while reinstalling it, our command read the CycloneDDS path from `bridge/.envrc`. That
  file isn't in git, so the service's folder didn't have it, and the path ended up blank.
- **Fix:** the service has its own folder, so switching branches no longer affects it. The install steps now say to
  check that the path exists.
- **Lesson:** never run a service from the folder you work in. `journalctl -u h2-doctor` gave the reason both times.
- **More:** [DEPLOY.md](DEPLOY.md)

### Renaming the project folder broke the bridge

*2026-12-03*

- **Problem:** after we renamed the folder above the project, the tests wouldn't start, and then couldn't find
  CycloneDDS.
- **What we tried:** deleting `.venv` and running `uv sync` again. The CycloneDDS error came back.
- **Cause:** the old path was stored in two places: in the scripts inside `.venv`, and in the CycloneDDS package,
  which remembers where its library was when it was built. `uv` kept reusing its saved copy of that build.
- **Fix:** from `bridge/`, with `CYCLONEDDS_HOME` set to the new path: `uv cache clean cyclonedds`, then
  `rm -rf .venv && uv sync`.
- **Lesson:** a virtual environment can't be moved. After moving a folder, clear the cached build too.

### Three of the robot's four camera devices were missing

*2026-12-11*

- **Problem:** `discovery` listed only one of the Thor's four video devices.
- **Cause:** we skipped every device numbered above 0. On a USB webcam that's right, because the second one has no
  pictures. The Thor numbers its cameras and their parts in one list, so its cameras are 0, 6, 8 and 10.
- **Fix:** skip those only for USB cameras. The robot's real device list is now a test.
- **Lesson:** a rule that works on your laptop may not hold on the robot. Turn real robot output into test data.

### The SDK never forgot a request that timed out

*Found 2026-12-10, fixed 2026-12-14*

- **Problem:** in development mode nothing answers our questions to the robot, and the bridge's memory would grow
  by about 130 MB a day.
- **What we tried:** we considered asking less often, changing the SDK on the robot, and reporting it to Unitree.
- **Cause:** a small mistake in Unitree's SDK. The line that should forget a timed-out request checks the wrong
  variable (`id` instead of `requestId`), so every one is kept.
- **Fix:** the bridge replaces that one function while it runs, and leaves the SDK's files alone. It checks first
  that the bug is still there, so it turns itself off once Unitree fixes it. On the robot, 50 unanswered requests
  left 50 behind before the fix, and 0 after.
- **Lesson:** count the things that leak. Total memory alone was a weak test, because Python holds on to memory.

<details>
<summary><b>The details, and when to remove our fix</b></summary>

In `unitree_sdk2py` 1.0.1 (`unitree_sdk2py/rpc/request_future.py`). Every RPC request (`GetFsmId`, `GetVolume`, ...) puts a *future* (the place its answer will go) on a waiting list, keyed by request id. An answer takes it off. On a timeout, the SDK means to take it off too (`client_base.py` calls `RemoveFuture`), but `RequestFutureQueue.Remove` checks the wrong name:

```python
def Remove(self, requestId: int):
    with self.__lock:
        if id in self.__data:            # Python's built-in id(), never a key: should be requestId
            self.__data.pop(requestId)
```

So every request that times out stays on the list for as long as the program runs, about **1.5 KB each** (measured). It adds up when nothing answers: in development mode the FSM poller's `fsm_id` fails every second (3102, see above), about **130 MB a day** for the boot service; `GetVolume` every 2 s leaks the same way when the voice service doesn't answer. Answered requests are fine.

- **Reproduce** (from `bridge/`, no robot needed): `RequestFutureQueue()`, `Set(7, RequestFuture())`, `Remove(7)`, then `Get(7)` still returns the future.
- **Our fix:** `bridge/src/h2_bridge/sdk_fixes.py` replaces `Remove` with a working one, in our process only (the SDK checkout is unchanged). `init_dds()` applies it before any RPC client exists, so everything in `h2_bridge` gets it. It first checks that `Remove` is still broken, so it does nothing once Unitree fixes the SDK. Tests: `bridge/tests/test_sdk_fixes.py`.
- **Not covered:** the standalone scripts in `bridge/features/` and `bridge/motion_tests/` don't call `init_dds()`, so they still leak on timeouts (they run for minutes, not days).
- **When Unitree updates the SDK:** if their `Remove` works, delete `fix_request_future_remove()` and its call in `dds_setup.py` (and the tests). Not reported upstream (decided 2026-12-14).
- **Confirmed on the robot (2026-12-14, development mode, `fsm_id` answering 3102):**
  - Counted directly: 50 `fsm_id` requests, then the live `RequestFuture` objects (`gc.get_objects()`). The SDK as shipped leaves **50**; with `init_dds()` (our fix) **0**.
  - The boot service at `fcc64e9`, 30 min with one timeout a second (540 in the last 9 min): memory 48.3 -> 50.6 MB, rising in steps and then flat for the last 5 min (a leak would add ~90 KB every minute). Python keeps the memory it takes in chunks, so total memory alone is a weak test; count the futures instead.

</details>

### The head cameras weren't found when started at boot

*2026-12-14*

- **Problem:** the cameras worked when started by hand. Started by a boot service, the camera program said "No
  cameras available".
- **Cause:** by hand, we also set `NVCAMERA_NITO_PATH=CONFIG`. The boot service didn't have it. It looks like a
  folder path but is a keyword for "use the older camera setup", and without it the program wants a file the H2
  doesn't have.
- **Fix:** the setting is now in the boot service. After a reboot, all four cameras came up with nothing done by
  hand.
- **Lesson:** a boot service doesn't get the settings from your terminal. Write down every `export` you use by
  hand, then test with a real reboot.
- **More:** [DEPLOY.md](DEPLOY.md#cameras-at-boot)

### The dashboard flashed white when switching layouts

*2026-12-14*

- **Problem:** every change of layout gave a short white flash.
- **Cause:** two things let the page's white background through. The panes faded in from see-through, and the 3D view
  went blank each time it was resized, until its next frame.
- **Fix:** the area behind the panes has the theme's colour, and the 3D view redraws right after a resize.
- **Lesson:** resizing a 3D canvas wipes it. Redraw at once; don't wait for the next frame.

### A fresh setup couldn't find CycloneDDS

*2026-12-16*

- **Problem:** while testing the setup steps in a fresh clone, everything installed but the bridge's tests
  stopped with "Failed to load CycloneDDS library".
- **What we tried:** first, setting `CYCLONEDDS_HOME` and building with Unitree's documented options. Then also
  pointing `LD_LIBRARY_PATH` at the library. Neither helped.
- **Cause:** on Fedora, CycloneDDS installs into a folder called `lib64`. Its Python package looks only in `lib`.
- **Fix:** build it with `-DCMAKE_INSTALL_LIBDIR=lib`.
- **Lesson:** test setup steps in an empty folder. The computer they were written on already has everything.

### The cameras looked faster than they are

*2026-12-16*

- **Problem:** the camera check said the head cameras send 34.5 pictures per second. We ask them for 30, and other
  runs the same day said exactly 30.0.
- **What we tried:** we wondered if 35 was simply the cameras' normal rate. Then we ran the check on fake cameras
  that make exactly 30, and it said 34 to 36 for those too. So the check was wrong, not the cameras.
- **Cause:** a camera sends some extra pictures in a burst when it starts, and the check counted them. On the robot,
  two checks in a row showed it: 34.0 just after the start, then 30.0 with the cameras already running.
- **Fix:** the camera relay waits 1 second after the first picture before it starts counting (`SETTLE_S` in
  `bridge/camera_relay/relay.py`).
- **Lesson:** when a number looks odd, measure something whose answer you already know. And don't measure a rate
  while the thing is still starting up.

### The robot's tags were one word wide

*2026-12-17*

- **Problem:** the tags that point at a joint were so narrow that the text broke after almost every word. The first
  home screen had this too.
- **Cause:** a tag hangs on a point that has no width, and the browser made the tag as narrow as it could.
- **What we tried:** letting the tag be as wide as its text. That fixed the words, but on a smaller screen the tag
  ran off the edge of the robot's pane.
- **Fix:** a tag is as wide as its text, up to 260 pixels, and never wider than the space left beside its joint
  (`updateTagSides()` in `dashboard/src/robot/RobotScene.ts`).
- **Still open:** it never gets narrower than 90 pixels, so in a very narrow pane (Drive on a small screen) the tag
  of a knee lifted to the side can still be cut off. Checkup shows the same message in full right below.
- **Lesson:** check a layout change on a small screen too, with a warning showing.

### The head camera's calibration was inside the camera all along

*2026-12-17*

- **Problem:** depth, distances and SLAM all need the head camera's calibration: each lens's numbers, and exactly
  where the two eyes sit relative to each other. We had none, and weren't even sure which camera it was.
- **What we tried, in order:**
  1. **Named the camera.** The driver's version says `S56C`, and the pictures (2560 x 1984, 30 fps, fisheye) match
     SENSING's Astra S56C. Unitree's spec table lists the same numbers for the H2 PLUS head camera.
  2. **Looked for a calibration file on the Thor**, by name and by content. Nothing: only other cameras' examples.
  3. **Wondered if it was a RealSense**, because Intel's RealSense software is installed and a sample preset names a
     D435I. It isn't: the preset is Intel's example file, copied by the installer, and a RealSense is a USB camera
     with a narrow view, not a GMSL2 fisheye.
  4. **Found a calibration recipe** (OpenMVIS, with a recording of an S56) and planned to calibrate with a printed
     board. The recording had one eye only and was probably a different version, so its numbers didn't apply.
  5. **Read SENSING's datasheet and 3D model** (zips in `temp/`). The datasheet mentions a memory chip (EEPROM)
     that stores the camera's calibration, and SENSING's wiki says it's done at the factory since 2023.
  6. **Looked for the chip.** The device tree moves it to address `0x30`-`0x33`, but the driver doesn't publish
     its contents, and nothing answered at `0x30`. It answered at its default address, `0x50` on bus 3.
  7. **Read it without writing anything.** SENSING's commands first send the address to read from. On a small chip
     that message would have written a byte into the chip, and we didn't know its size. So we used plain reads,
     which continue from wherever the chip stopped, and copied 2 KB.
  8. **Decoded the bytes** by trying every position as a number and keeping the ones a camera would have: two
     focal lengths near 1186, picture centres near the middle, four small lens-curve numbers per eye, a rotation
     close to "none", and −59.78 mm between the eyes. Plus the serial number `I06232288` and the lens's 2.67 mm.
- **How we checked it:** the numbers give a 139.9° x 101.9° view (spec: 140° x 102°). Straightening two saved
  pictures with them puts the same points on the same row (0.38 px apart), and flipping the eyes doesn't (2.6 px).
- **Fix:** the values and how to read them are in [CAMERAS.md](CAMERAS.md#calibration-read-from-the-camera-2026-12-17).
  No board calibration needed. Still to do: check depth against a tape measure.
- **Lesson:** before measuring something yourself, read the maker's datasheet: the answer may already be stored in
  the hardware. And when a command could write to hardware you don't fully know, find a way to only read.

## Why it's built this way

For choices that look odd until you know the reason. Say what it looks like, why it's like that, and what would
change our mind.

### Two files for telemetry's topics: `constants.py` and `core_topics.py`

*2026-12-16*

- **It looks like:** both files are about the same topics, so they could be one.
- **What each one holds:** `constants.py` has plain names and numbers that several files use, mostly topic names.
  `core_topics.py` says which Unitree message class each topic uses, and how often it should arrive.
- **Why they're separate:** the message classes come from Unitree's SDK, so `core_topics.py` loads the SDK and
  CycloneDDS. `constants.py` loads nothing. Many files read it, and most only need a name. In one
  file, checkup's joint rules, for example, would load all the robot's libraries to look up a topic name, and would
  stop working on a computer where CycloneDDS isn't set up.
- **What it costs:** almost nothing. Each topic name is written once, in `constants.py`, and `core_topics.py` uses
  it from there. Loading takes under 1 ms against about 145 ms.
- **So:** a name or number that more than one file uses goes in `constants.py`. One that a single file uses stays in
  that file. Anything that needs an SDK class goes in `core_topics.py`.
- **We'd merge them if:** the message classes no longer needed the SDK.
