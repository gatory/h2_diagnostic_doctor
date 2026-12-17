# Sensors: what to watch out for

The quirks we found in the H2's data, sensor by sensor. Read a sensor's section before you build on it.

Each section says what the sensor gives us, what to watch out for, what's normal on our robot, and what we still
don't know. Dates say when we found something out. *Unconfirmed* means it's our best guess.

For the list of every input and how to read it, see [DATA_CATALOG.md](DATA_CATALOG.md).

| Sensor | Topic | Rate |
|---|---|---|
| [Body joints](#body-joints) | `rt/lf/lowstate`, `motor_state` | 20 Hz |
| [Body IMUs](#body-imus) | `rt/lf/lowstate`, `imu_state` (pelvis) and `rt/lf/secondary_imu` (torso) | 20 Hz |
| [Remote controller](#remote-controller) | `rt/lf/lowstate`, `wireless_remote` | 20 Hz |
| [Hands](#hands) | `rt/dex5/left/state`, `rt/dex5/right/state` | about 100 Hz |
| [Battery](#battery) | `rt/lf/bmsstate` | 20 Hz |
| [Main board](#main-board) | `rt/lf/mainboardstate` | 20 Hz |
| [Robot mode](#robot-mode-fsm) | not a topic: we ask for it | about once a second |
| [Microphone and speech](#microphone-and-speech) | a network stream, and `rt/audio_msg` | only while listening |
| [Cameras](#cameras) | the camera relay, over HTTP | 30 and 15 pictures a second |
| [Lidar and mapping](#lidar-and-mapping) | nothing we can use yet | |

**Words used here**

- **Slot**: a position in a list the robot sends, e.g. `motor_state[3]` is the left knee.
- **`q`, `dq`, `tau`**: a joint's angle, speed and torque.
- **PC1, PC2, Thor**: the robot's computers. PC1 (192.168.123.161) runs Unitree's motion control, PC2
  (192.168.123.162) runs extras such as the wrist cameras, and the bridge runs on the Thor.
- **Our recordings**: unless it says otherwise, three 60-second recordings from 2026-11-26, with the robot standing
  and nothing moving on purpose.

## All topics

- **Use the `rt/lf/` copies.** `rt/lowstate` and `rt/lowcmd` run at about 1,000 messages a second, too many for Python
  to keep up with. Our first prototype subscribed to everything, and saw 20 Hz topics at 10 Hz.
- **Subscribe with the humanoid types, `unitree_hg`.** With the robot-dog types (`unitree_go`) you receive nothing, and
  DDS gives no error. Unitree's own software seems to have this problem on four topics:

  | Topic | Sent by (`unitree_hg`) | Reader with the wrong type (`unitree_go`) | Readers with the right type |
  |---|---|---|---|
  | `rt/lowstate` | `basic_service` (PC1) | `dog_control_pub` (PC2) | `humanoid`, `state_estimator_service`, `python3` (PC1) |
  | `rt/lf/lowstate` | `basic_service` (PC1) | `bms_ctr` (PC2) | `motion_switcher_service`, `unitreeWebRTCClientMaster` (PC1) |
  | `rt/sportmodestate` | `humanoid` (PC1) | `dog_cmd` (PC2) | `python3` (PC1) |
  | `rt/lf/sportmodestate` | `humanoid` (PC1) | `python3` (PC1) | `unitreeWebRTCClientMaster` (PC1) |

  Found with `discovery` on 2026-11-23 (`discovery show --endpoints <topic>` shows it). *Unconfirmed:* we haven't
  checked which of these readers really receive nothing.
- **Some topics can't be read from Python.** `rt/lf/sportmodestate` (`unitree_hg` `SportModeState_`) and
  `rt/dog_imu_raw` (`sensor_msgs` `Imu_`) use message types the Python SDK doesn't have (2026-12-11).
- **Some fields are never filled in.** They always read 0, which looks like a real value. The sections below name them.
  The dashboard hides them while they're 0, so they'll show up if an update starts using them.

## Body joints

**Gives us:** angle, speed, torque, two temperatures, a mode and error bits for each of 31 joints.
Names and limits are in `bridge/src/h2_bridge/robot/joints.py`.

**Watch out for**

- **35 slots arrive, only 0 to 30 are joints.**
- **In AB mode, some angles aren't angles.** The ankles' and the waist's roll and pitch are driven by pairs of motors
  (slots 4, 5, 10, 11, 13, 14). When `mode_pr` is 1 (AB), `q` is the raw motor position for these. When it's 0 (PR, the
  default), it's the joint's angle. Checkup skips them in AB mode. All our recordings are in PR mode.
- **`head_pitch` rests past its limit.** It sat at 0.8411 for a whole recording, and the limit is 0.8377. The head is
  probably lying on its stop. Checkup only calls a joint "past its limit" when it's more than 0.02 rad beyond.
- **The hip roll limits in the spec are wrong for our robot.** We pushed each leg to its stops by hand, in damping mode
  (2026-11-27), and use what we measured:

  | Stop | Left | Right | Spec | Difference |
  |---|---|---|---|---|
  | inner (left min, right max) | -0.5898 | +0.5905 | 0.467441 | the real stop is about 0.12 rad further out |
  | outer (left max, right min) | +2.081 | -2.076 | 2.1688605 | the real stop is about 0.09 rad sooner |

  Left and right mirror each other, so the code uses the farther of each pair for both: 0.5905 and 2.081.
- **`vol` (motor voltage) always reads 0.0.**
- **Unitree's docs list fields we don't get:** `q_raw`, `dq_raw` and `ddq_raw`. Our SDK has another version of the
  message.

**Normal on our robot**

- A joint at rest never stays *exactly* the same for long, because of sensor noise. The longest was 1.14 s
  (`R_hip_roll`). So a value that doesn't change for 5 s means a stuck reading.
- Apart from `head_pitch`, no joint came closer than 0.054 rad to a limit (`L_wrist_roll`).
- `motorstate` is 0 on every motor, and there are no NaN values.

**Still unknown**

- `mode`: reads 10 on the body. Unitree's docs give 0 (off) and 1 (on), but only for commands.
- The unit of `tau_est`. Probably N·m.
- `mode_machine`: "H2 model", say the docs. Ours reads 1.
- The left knee's inner stop measured -0.118 and the right's -0.070 (spec -0.087), and the right hip yaw stopped at
  -2.043 while the left reached -2.836. Both need measuring again, so the code still uses the spec.

<details>
<summary><b>Field meanings, from Unitree's docs</b></summary>

From Unitree's H2 SDK Development Guide, "Basic Services Interface" (updated 2026-11-24). It covers the body only, not
the hands, battery or main board.

| Field | Meaning |
|---|---|
| `mode_pr` | how the ankles and waist are controlled: 0 PR (default), 1 AB |
| `mode_machine` | H2 model |
| `tick` | goes up by 1 every millisecond; we use it as the up time |
| `q`, `dq`, `ddq` | position (rad), speed (rad/s), acceleration (rad/s²) |
| `tau_est` | torque (no unit given) |
| `temperature[2]` | motor temperature: surface, then winding. No unit given; we take it as °C, not checked with a thermometer |
| `vol` | motor voltage |
| `motorstate` | error bits, below |

</details>

<details>
<summary><b>Motor error bits (<code>motorstate</code>)</b></summary>

Decoded by `decode_motorstate()` in `bridge/src/h2_bridge/robot/motors.py`. The hands send the same type, so the same
bits most likely apply there (*unconfirmed*).

| Bit | Error | Bit | Error |
|---|---|---|---|
| 0x1 | Overcurrent | 0x800 | Rotor Encoder 2 Error |
| 0x2 | Transient Overvoltage | 0x1000 | Output Encoder Error |
| 0x4 | Sustained Overvoltage | 0x2000 | Calibration/BOOT Data Error |
| 0x8 | Transient Undervoltage | 0x4000 | Abnormal Reset |
| 0x10 | Chip Overheating | 0x8000 | Motor Lock / Master Control Authentication Error |
| 0x20 | MOS Overheating/Overcooling | 0x10000 | Chip Verification Error |
| 0x40 | MOS Temperature Anomaly | 0x20000 | Calibration Mode Warning |
| 0x80 | Housing Overheating/Overcooling | 0x40000 | Communication Check Error |
| 0x100 | Housing Temperature Anomaly | 0x80000 | Driver Version Too Low |
| 0x200 | Winding Overheating | 0x40000000 | Disconnection timeout (motor side) |
| 0x400 | Rotor Encoder 1 Error | 0x80000000 | Disconnection timeout (PC side) |

</details>

## Body IMUs

**Gives us:** tilt (`rpy`), rotation speed and acceleration, from two sensors: one in the pelvis, one in the torso above
the waist.

**Watch out for**

- **Don't compare their yaw.** Each one's yaw drifts by itself, because nothing tells it where north is. They differed
  by up to 0.48 rad while the waist turned less than 0.08 rad.
- **Roll and pitch can be compared.** Pelvis minus torso equals minus the waist's roll and pitch. Checkup uses this to
  spot a bad IMU, but not in AB mode, where the waist's angles aren't angles.

**Normal on our robot:** the two agree with the waist joints to within 0.041 rad.

**Still unknown**

- `temperature` reads 78 to 81: °C of a heated chip, or °F.
- The order in which `rpy`'s turns are applied, and the signs on the real robot.

## Remote controller

**Gives us:** 16 buttons, two sticks, and whether a controller is connected. Decoded by `decode_remote()` in
`bridge/src/h2_bridge/robot/remote.py`.

The 40 bytes, from Unitree's "Remote Control Data" page (updated 2026-05-29) and our recordings:

| Bytes | Meaning |
|---|---|
| 0-1 | 0x55 0x51 while a controller is connected, zeros when not |
| 2-3 | buttons, one bit each: R1, L1, start, select, R2, L2, F1, F2, A, B, X, Y, up, right, down, left |
| 4-23 | five numbers from -1.0 to 1.0: `lx`, `rx`, `ry`, `L2`, `ly` |
| 24-39 | the docs say unused |

**Watch out for**

- **The `L2` number stays 0.0 even when L2 is held.** Use its button bit.
- **Bytes 38 and 39 aren't always 0**, whatever the docs say.
- **R2 + A does nothing on our H2** in any mode (2026-12-15). On Unitree's G1 it means "run". Check again after a
  firmware update.
- The example in Unitree's docs uses the robot-dog type. On the H2 it's `unitree_hg`.

**Still unknown**

- What bytes 38 and 39 are. With only buttons held, byte 39 is the two button bytes XORed. Otherwise no simple checksum
  fits.
- Whether every bit matches the button of that name. Press each one once while recording to check. `lx` and `ry` never
  moved in our recordings.

## Hands

**Gives us, for each Dex5 hand:** 20 motors, 16 pressure pads, an IMU, error codes and power readings.

**Watch out for**

- **Each finger has 4 slots but 3 real joints.** The fingertip is linked to the middle joint and follows it at a ratio
  of about 0.86. A pair that drifts far from that may have a damaged link.
- **The thumb gives positions only.** No temperature, and mode 0. It's probably a different kind of joint
  (*unconfirmed*).
- **At the end of its range, a hand motor's value freezes.** That's not a fault. The right `thumb_base_swing` rests on
  its stop at -0.58676 and didn't change for 42 to 60 s. Fully curled fingers read exactly 1.69269 (`mid_bend`) and
  1.39608 (`tip_bend`). Every value that froze was within 0.035 rad of an end, so checkup ignores frozen values within
  0.05 rad of one.
- **`power_v` isn't the supply voltage as it stands.** It reads about 2.4, and the spec says 24 to 60 V. Perhaps it's in
  tens of volts.
- **The hand IMU's `rpy` is never filled in.** Its rotation speed and acceleration do work.
- **The hand IMU's `temperature` reads 6489 to 6509.** Probably hundredths of a °C.

**Normal on our robot**

- Away from its stops, no hand value stayed the same for more than 0.11 s.
- `error` is `[0, 0]`.
- Finger motors read 39 to 66 °C at rest. The spec's -20 to 60 °C is for the air around the hand, and Unitree gives no
  limit for the motors.

**Still unknown**

- Whether `knuckle_swing` and `knuckle_bend` are swapped. Spread the fingers while recording, and see which slot moves.
- Whether `q = 0` is the spec's zero. The bend joints suggest it is: fully curled, they end within 0.035 rad of the
  spec's range.
- Which pressure pad is where, and their unit. The spec has 94 sensors on 15 pads, but 16 pads of 12 cells arrive, with
  6 cells used in each. The palm should need 10.

<details>
<summary><b>Joint names and the spec sheet</b></summary>

From Unitree's Dex5-1 / Dex5-1P spec sheet, compared with a recording of each finger curling (2026-11-24).

| Spec name | Ours | Motion |
|---|---|---|
| Knuckles 0 | `<finger>_knuckle_swing` | side to side at the knuckle (±22°) |
| Knuckles 1 | `<finger>_knuckle_bend` | curl where the finger meets the hand (0-90°) |
| Knuckles 2 | `<finger>_mid_bend` | curl at the middle joint (0-95°) |
| Knuckles 3 | `<finger>_tip_bend` | curl nearest the fingertip (0-81°), follows `mid_bend` |
| Thumb Joint 0-3 | `thumb_base_swing`, `_base_bend`, `_mid_bend`, `_tip_bend` | assumes the spec counts from the base (*unconfirmed*) |

`<finger>` is `index`, `middle`, `ring` or `pinky`.

- **Coupling:** curling moved a finger's 3rd and 4th slots by about 1.6 and 1.4 rad. The spec's ranges, 95° and 81°, have
  the same ratio.
- **Pads in the spec:** palm 2x5, then 5 finger pads, 5 fingertips and 4 finger roots at 2x3 each.
- **Rate:** 1 kHz inside the hand over USB, sent on at about 100 Hz.
- **Mechanical:** 1100 g; 217.3 x 127.5 x 72.1 mm flat; fingertip force 10 N; repeatability ±1 mm; smallest grip 10 mm;
  holds 3.5 kg palm down, 4.5 kg palm sideways (5 cm hard ball).

</details>

## Battery

**Gives us:** charge and health in %, voltage, current, 18 cell voltages, 5 temperatures, charge cycles.

**Watch out for**

- **40 cell slots arrive, only the first 18 are real.**
- **Voltages are in millivolts.** `bmsvoltage[0]` equals the 18 cells added up.
- **Temperatures are in °C** (settled 2026-12-07).

**Normal on our robot:** cells 11 to 30 mV apart, temperatures of 20 to 28 °C at rest.

**Still unknown**

- `current`: probably mA, and negative while discharging. Plug in the charger and see if the sign flips.
- `bmsstate`: looks like status flags.
- Which temperature is which part.

## Main board

**Gives us:** 4 temperatures.

**Watch out for**

- **`fan_state` and `value` are never filled in.** All six fans read 0 while you can hear them running.
- **6 temperature slots arrive, only the first 4 are real.** They're in °C (settled 2026-12-07).

**Normal on our robot:** 29 to 53 °C at rest.

**Still unknown:** what `state` means (probably status flags), and which temperature is which part.

## Robot mode (FSM)

**Gives us:** which mode the robot is in. It isn't sent on a topic we can read, so the bridge asks for it about once a
second (`bridge/src/h2_bridge/robot_queries.py`).

| Mode | Id | Robot's name |
|---|---|---|
| Zero torque | 0 | Invalid |
| Damp | 1 | Passive |
| Ready | 4 | FixStand |
| Walk 1 | 601 | HybridWalk |
| Walk 2 | 703 | PhaseWalk |

Measured on 2026-11-27: we set each mode with the remote and read the id 3 times.

**Watch out for**

- **In development mode nothing answers.** Unitree's walking controller is off, and it's the one we ask. You get error
  3102, "nobody is listening". The dashboard's gear row turns red, and that's not a fault.
- **No question tells you it's development mode.** `CheckMode` says "ai" in both modes.
- **The `LocoClient` questions go to the `sport` service**, `/api/sport`, not `/api/loco`.
- **Error 7301** comes back for `GetBalanceMode`, `GetStandHeight` and `GetSwingHeight`. Probably "not available in this
  mode" (*unconfirmed*).
- **"Accepted" doesn't mean it happened.** Asked to go from Ready to 502 or 503, the robot answered 0 (accepted) and
  stayed in Ready.

<details>
<summary><b>More: every mode, and what disappears in development mode</b></summary>

- **The robot lists 12 modes and 252 motion clips** (`discovery --modes`): 0 Invalid, 1 Passive, 2 Protection, 3 Sit,
  4 FixStand, 5 HybridPassive, 100 BeyondMimic, 502 HumanMimic, 503 HumanMimic2, 601 HybridWalk, 701 WalkNew,
  703 PhaseWalk.
- **Normal mode** (2026-11-27): everything answers within milliseconds. `CheckMode` gives
  `{"form": "0", "name": "ai"}` and `GetArmSdkStatus` gives True. 6 of our 9 questions get a real answer; the other 3
  give 7301.
- **Development mode** (2026-12-02, confirmed 2026-12-11): only `CheckMode` and `GetVolume` answer. Nothing serves
  `/api/sport`. The SDK prints `[ClientStub] send request error` at every attempt.
- **Topics missing in development mode:** `hight_map`, `rt/loco_sdk` and `rt/unitree_slam/high_rate_odometry`.
  `rt/lf/sportmodestate` is still there, but nobody sends on it.

</details>

## Microphone and speech

**Gives us:** raw sound (16 kHz, one channel) as a network stream, and recognised speech as text on `rt/audio_msg`.
Commands and setup are in [VOICE.md](VOICE.md). Measured on 2026-12-01.

**Watch out for**

- **No sound usually means it's switched off.** L1 + L2 on the remote goes through three voice modes, and in "close
  interaction" the microphone sends nothing. A broken microphone would look the same, so checkup doesn't judge it.
- **Even when on, sound only flows while the robot is listening.** It starts and stops with a chime.
- **It isn't on DDS.** It's a UDP multicast stream from PC1, `239.168.123.161:5555`.
- **Packets are 5120 bytes**, one about every 160 ms. A smaller receive buffer cuts each one without any error, and the
  recording sounds choppy. Unitree's own example uses 2048.
- **Speech text has fields that never change:** `is_final` is always false and `confidence` always 0.5.
- **Noise becomes junk text**, like `'。'` or `'1？'`. Short phrases come out right, longer sentences often don't.
- **The Thor has no microphone or speaker.** Both are on PC1.

**Normal on our robot:** a quiet room is about -52 dBFS, and speech at 1 m is -35 to -22 dBFS.

**Still unknown**

- Whether the 4 microphones can be read separately, to tell where a voice comes from. The stream has one channel, and
  the text's `angle` was 0.
- How key mode, the third voice mode, behaves.

## Cameras

**Gives us:** two head cameras (the eyes) and two wrist cameras, through the camera relay on port 8090. Setup and
commands are in [CAMERAS.md](CAMERAS.md).

**Watch out for**

- **`head/0` and `wrist/0` are the robot's left** (checked 2026-12-10).
- **The head pictures are strongly curved.** The lenses are fisheye. Each picture is one eye, not two side by side.
- **Only one program can open a camera.** Go through the relay, which shares it.
- **The head cameras need a setup step after every boot.** On our robot, services do it. By hand, don't forget
  `NVCAMERA_NITO_PATH=CONFIG`, or no camera is found.
- **Don't use `ssh -X` when you start them by hand.** They fail with `Failed to create FrameConsumer`.
- **Ask the wrist cameras for MJPEG.** Their default format only reaches 5 pictures a second.
- **Don't count pictures right after a start.** A burst arrives first: we measured 34 a second from a 30-a-second
  camera. The relay waits 1 s before counting.
- **Two of the Thor's four camera ports are empty**, though all four show up as devices.

**Normal on our robot:** 30 pictures a second from the head, 15 from the wrists, as the relay asks for.

**Still unknown:** what a covered lens looks like in the relay's numbers (`jpeg_kb`).

## Lidar and mapping

From a scan on 2026-11-23. We haven't checked any of this on the running robot.

- **There's no raw lidar data on DDS.** The only point cloud anyone sends is `rt/point_in_map`, from `unitree_slam` on
  PC2.
- **Unitree's mapping uses the lidar, and wasn't running.** `unitree_slam` waits for topics such as
  `rt/lio_sam_ros2/deskew/cloud_deskewed`, and nothing sends them. `unitreeWebRTCClientMaster` reads
  `rt/unitree/slam_mapping/points` and `/odom`, and `rt/api/slam_operate` is the service that controls mapping.
- **We found no mapping from the stereo cameras**, though Unitree's docs mention it.
- **The lidar may be a RoboSense** (*unconfirmed*): a program called `rs_lidar_cheak` runs on PC2.
- `rt/utlidar/range_info` has a reader, but nobody sends it.
- The Python SDK has every type involved: `PointCloud2_`, `PointStamped_`, `Odometry_`, `HeightMap_`,
  `OccupancyGrid_`, `String_`.

## Plugging in a new sensor

From Unitree's port table for the extension board.

> [!WARNING]
> Port 1 carries the battery's 54-75.6 V. Never use it for a 9-27 V device.

| Port | Gives |
|---|---|
| 1 | battery 54-75.6 V / 10 A, RS-485 |
| 2, 11 | 24 V / 10 A, CAN |
| 10 | 12 V / 10 A, RS-485 |
| 12 | gigabit network, 192.168.123.x |
| 15 | gigabit network, 192.168.124.x |
| 3 to 9 | USB-C, USB 3.0, most with 5 V / 2 A |

- The power ports are XT30(2+2) male: 2 power pins and 2 signal pins. The signal lines go to PC2.
- The USB ports go to PC2, or to PC3 and PC4 if those optional computers are fitted.
- A Livox Mid-360 lidar would fit: power from port 2, data on port 12, and its address changed to 192.168.123.x. It needs
  an XT30(2+2) female adapter, which we don't have.

## Adding what you find

Put it under its sensor, in the right list, with the date and how you found it out. When you settle something under
"Still unknown", move it up, and update `dashboard/src/ui/telemetry/unknowns.ts`, which puts the `?` marks in the
dashboard and has a test to try for most of them.

If it cost you real time, tell the story in the [journal](JOURNAL.md) too.
