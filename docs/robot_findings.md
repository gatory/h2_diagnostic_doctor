# Robot findings

Facts about the H2 EDU learned from the bridge's own tools. Each one says where it came from, so it can be re-checked.

## Topics with more than one message type (from discovery, 2026-11-23)

Source: `bridge/outputs/discovery/2026-11-23/snapshot_155001_eth10.json` (taken on the Thor, `eth10`, domain 0, 10 s).
See it with `h2-doctor discovery show --endpoints <topic>`.

DDS only connects a writer and a reader whose message types match. On these 4 topics, the writer uses the humanoid type (`unitree_hg`), but one reader uses the quadruped type (`unitree_go`), which has a different layout. That reader most likely **receives nothing**, and DDS gives no error. It looks like leftover quadruped (Go2) code in Unitree's shared software stack. *Unconfirmed: verifying it needs a check of which readers actually matched.*

| Topic | Writer (`unitree_hg`) | Reader using `unitree_go` (mismatch) | Readers using `unitree_hg` (match) |
|---|---|---|---|
| `rt/lowstate` | `basic_service` (PC1) | `dog_control_pub` (PC2) | `humanoid`, `state_estimator_service`, `python3` (PID 2402), all PC1 |
| `rt/lf/lowstate` | `basic_service` (PC1) | `bms_ctr` (PC2) | `motion_switcher_service`, `unitreeWebRTCClientMaster`, both PC1 |
| `rt/sportmodestate` | `humanoid` (PC1) | `dog_cmd` (PC2) | `python3` (PID 2402, PC1) |
| `rt/lf/sportmodestate` | `humanoid` (PC1) | `python3` (PID 1493, PC1) | `unitreeWebRTCClientMaster` (PC1) |

PC1 = `unitree-h2` (192.168.123.161), PC2 = `unitree-H2-pc2` (192.168.123.162).

**What this means for the bridge:**
- **Telemetry must subscribe with the `unitree_hg` type** (`unitree_hg.msg.dds_.LowState_` etc.). A `unitree_go` subscriber would silently get no data, exactly like the readers above.
- **A per-endpoint type check is a good diagnostic**: any topic whose readers use a different type than its writer is a likely silent failure. Not built yet: the `--endpoints` table shows types per topic (in the title), not per endpoint.

## Dex5 hand: the spec sheet matches the recorded data (2026-11-24)

Sources: Unitree's Dex5-1 / Dex5-1P spec sheet (unitree.com) and the MVP's test T2 (curling each finger, `../h2_diagnostics/docs/field_map.md`). Encoded in `bridge/src/h2_bridge/robot/joints.py` (`HAND_JOINTS`).

- **Each finger has 4 slots but 3 degrees of freedom.** The spec lists 4 joints per finger ("Knuckles 0-3") and says knuckle 3 is *coupled* to knuckle 2. T2 saw a finger's 3rd and 4th slots move most when curling, ~1.6 and ~1.4 rad, at a steady ratio of ~0.86. The spec's ranges, 95° (1.66 rad) and 81° (1.41 rad), give 0.85. So slots 2 and 3 of each finger are knuckles 2 and 3, and slot 3 follows slot 2.
- **Still open:** which of slots 0 and 1 is the sideways swing (±22°) and which is the base bend (0-90°). Also whether `q` uses the spec's zero, so the limits can't drive warnings yet.
- **The thumb is probably a different joint type.** The spec has "12 composite transmission joints + 4 gear transmission joints". The thumb's 4 slots report position only (no temperature, mode 0), which fits it being the 4 gear joints. *Unconfirmed.*
- **Pressure: 94 sensors on 15 pads** (palm 2x5, 5 finger pads, 5 fingertips and 4 finger roots at 2x3 each). The message has 16 pad slots of 12 cells, with 6 used per pad (= 2x3) as observed. The palm's 2x5 would need 10; unchecked.
- **`power_v` is not the supply.** The spec says 24-60 V; the robot reports ~2.4 V.
- **Rates:** the hand runs at 1 kHz over USB internally; the robot republishes it at ~100 Hz on DDS.

- **Temperature:** the spec's -20-60 °C is the *ambient* range. Finger motors already read 42-66 °C at rest (MVP), and Unitree publishes no motor limit.
- **Mechanical (spec):** 1100 g; 217.3 x 127.5 x 72.1 mm flat; fingertip force 10 N; repeatability ±1 mm; smallest grip 10 mm; holds 3.5 kg palm down, 4.5 kg palm sideways (5 cm hard ball).

### Joint names in `robot/joints.py`

| Spec name | Ours | Motion |
|---|---|---|
| Knuckles 0 | `<finger>_knuckle_swing` | side to side at the knuckle (±22°) |
| Knuckles 1 | `<finger>_knuckle_bend` | curl where the finger meets the hand (0-90°) |
| Knuckles 2 | `<finger>_mid_bend` | curl at the middle joint (0-95°) |
| Knuckles 3 | `<finger>_tip_bend` | curl nearest the fingertip (0-81°), follows `mid_bend` |
| Thumb Joint 0-3 | `thumb_base_swing`, `_base_bend`, `_mid_bend`, `_tip_bend` | assumes the spec counts from the base, like the fingers (unconfirmed) |

`<finger>` is `index`, `middle`, `ring`, `pinky` (the spec's "little finger"). `knuckle_swing` and `knuckle_bend` may be swapped until tested: spread the fingers while recording and see which slot moves.

**Useful for diagnostics:** a coupled pair whose ratio drifts far from ~0.86 hints at a slipping or broken linkage (`HAND_COUPLED`, `HAND_COUPLING_RATIO`).

## Healthy-robot baselines for checkup (2026-11-26)

From the three 60 s recordings of 2026-11-26 (`outputs/telemetry/2026-11-26/`, robot standing, nothing moving on purpose). These set checkup's limits (`bridge/src/h2_bridge/checkup/limits.py`).

- **`head_pitch` rests past its limit.** It sat at q = 0.8411 for a whole recording; the limit is 0.8377 (`robot/joints.py`), so 0.003 rad past. Probably the head lying on its hard stop, with a limit that's slightly off or rounded. Checkup only counts a joint as past its limit when it's more than 0.02 rad past (room for encoder noise and rounded limits). The closest any other joint came to a limit at rest was 0.054 rad inside it (L_wrist_roll).
- **Body joints never hold a bit-identical `q` for long.** At rest, the longest run of an unchanged `q` was 1.14 s (R_hip_roll); encoder noise changes the value. So a joint whose `q` doesn't change for 5 s is a real sign of a stuck reading.
- **A hand motor at an end of its range reads a clamped, unchanging value.** The right `thumb_base_swing` was bit-identical for 42-60 s in all three recordings: it rests at -0.58676, on its spec stop (-33.5° = -0.585). Fully curled fingers (`limit_test` recording) read exactly 1.69269 (`*_mid_bend`, spec end 1.658) and 1.39608 (`*_tip_bend`, spec end 1.414). Every hand value held still for 2 s or more, in all four recordings, was within 0.035 rad of a spec range end. So it's not a stuck sensor: checkup's hand frozen rule skips a motor within 0.05 rad of a range end (`HAND_AT_STOP`). Away from the ends, no hand `q` stayed unchanged for more than 0.11 s.
- **The hand's `q` seems to use the spec's zero.** Full curl reads within 0.035 rad of the spec's range end on the bend joints. That's evidence (not yet proof) that `q = 0` is the spec's zero; still open for `knuckle_swing`/`knuckle_bend`, which weren't driven to their ends.
- **The two body IMUs agree in roll and pitch, not yaw.** pelvis - torso in roll and pitch equals minus the waist joints' roll and pitch (`waist_roll`, `waist_pitch`) to within 0.04 rad. Yaw differs by up to 0.48 rad while the waist yaw moves less than 0.08 rad: each IMU's yaw drifts on its own (no absolute heading), so yaw can't be compared.
- **The hand IMUs' `temperature` reads 6489-6509** (the body IMUs: 78-81). *Open:* a different unit or scale; 6500 as centi-degrees would be 65.00 °C, close to the finger motors' 39-62 °C. Not used by checkup until confirmed.
- **Battery cell spread** (max - min of the 18 cells): 11-30 mV. **`motorstate`** was 0 on every body and hand motor, and the hands' **`error`** was always `[0, 0]`. No NaN values anywhere.
- **The two body IMUs agree.** Pelvis minus torso, in roll and pitch, matched the waist joints to within 0.041 rad.

## Hip roll limits: measured, not the spec's (2026-11-27)

Each leg was pushed by hand to each hard stop and held about 5 s, in damping mode (recording `LR_hips_091601_eth10`; recordings aren't in git).

| Stop | Left | Right | Spec | Difference |
|---|---|---|---|---|
| inner (left min, right max) | -0.5898 | +0.5905 | 0.467441 | the spec is ~0.12 rad short of the real stop |
| outer (left max, right min) | +2.081 | -2.076 | 2.1688605 | the spec is ~0.09 rad past the real stop |

The two sides mirror each other, so `robot/joints.py` uses the farther of each pair for both: 0.5905 and 2.081.

## Official LowState_ field meanings (Unitree H2 SDK docs)

From Unitree's H2 SDK Development Guide, "Basic Services Interface" (last updated 2026-11-24). It covers the body only: `rt/lowstate` / `LowState_` and its `MotorState_` and `IMUState_` (`rt/lf/lowstate` is the 20 Hz copy). Hands, battery and main board aren't in it.

| Field | Meaning (docs) | Used in |
|---|---|---|
| `mode_pr` | parallel mechanism (ankles and waist) control mode: **0 PR** (default), **1 AB** | dashboard title; checkup skips the ankle/waist angles in AB |
| `mode_machine` | H2 model | dashboard title ("model") |
| `tick` | increments every 1 ms | dashboard title ("up N s") |
| `MotorState_.q`, `dq`, `ddq` | joint feedback position (rad), speed (rad/s), acceleration (rad/s²) | everywhere |
| `MotorState_.tau_est` | joint feedback torque (no unit given) | dashboard "tau N·m?" |
| `MotorState_.temperature[2]` | motor temperature: **surface and winding** | dashboard "T surface/winding" |
| `MotorState_.vol` | terminal voltage of the motor | not shown: reads 0.0 on our robot |
| `MotorState_.motorstate` | **error bits** (table below, in `robot/motors.py`) | dashboard "m/err"; checkup's motor_errors names them |
| `MotorState_.mode` | current motor mode (the command side says 0 disable, 1 enable; the state reads 1 or 10 on our robot) | dashboard, still "?" |
| `IMUState_.rpy`, `temperature` | Euler angles; IMU temperature (no unit given) | dashboard |

- **AB mode changes what `q` means.** In AB mode the parallel-linkage slots (ankle roll/pitch 4, 5, 10, 11 and waist roll/pitch 13, 14: `PR_LINKAGE_JOINTS` in `robot/joints.py`) report raw motor positions, not joint angles. Checkup's joint-limit rule skips them and its IMU-agreement rule reports no data in AB mode. All our recordings so far are in PR mode.
- **The docs' `MotorState_` has fields our SDK's message doesn't**: `q_raw`, `dq_raw`, `ddq_raw` ("reserve"). The Python SDK in use is a different version of the message; nothing reads them.
- **Motor error codes** (`motorstate` bits): 0x1 Overcurrent, 0x2 Transient Overvoltage, 0x4 Sustained Overvoltage, 0x8 Transient Undervoltage, 0x10 Chip Overheating, 0x20 MOS Overheating/Overcooling, 0x40 MOS Temperature Anomaly, 0x80 Housing Overheating/Overcooling, 0x100 Housing Temperature Anomaly, 0x200 Winding Overheating, 0x400 Rotor Encoder 1 Error, 0x800 Rotor Encoder 2 Error, 0x1000 Output Encoder Error, 0x2000 Calibration/BOOT Data Error, 0x4000 Abnormal Reset, 0x8000 Motor Lock / Master Control Authentication Error, 0x10000 Chip Verification Error, 0x20000 Calibration Mode Warning, 0x40000 Communication Check Error, 0x80000 Driver Version Too Low, 0x40000000 Disconnection timeout (motor side), 0x80000000 Disconnection timeout (PC side). The hands send the same `MotorState_` type, so the same bits most likely apply there (unconfirmed).

## Remote controller: `LowState_.wireless_remote` (Unitree H2 SDK docs + our recordings)

From Unitree's H2 SDK Development Guide, "Remote Control Data" (last updated 2026-05-29): the 40 raw bytes are an `xRockerBtnDataStruct`. Decoded by `decode_remote()` in `bridge/src/h2_bridge/robot/remote.py`; not shown on the dashboard or checked by checkup yet.

| Bytes | Docs | Seen in our 2026-11-26 recordings |
|---|---|---|
| 0-1 | `head[2]` | **0x55 0x51 while a controller is connected**, all zeros when not (`recording_100548`, `limit_test`): a free "remote connected" signal |
| 2-3 | buttons, uint16 little-endian, one bit each: R1, L1, start, select, R2, L2, F1, F2, A, B, X, Y, up, right, down, left (bit 0 to 15) | decodes to plausible presses: L2, L2+B, R2+Y, A, B, X, Y, up/down/left/right |
| 4-23 | five float32 in this order: `lx`, `rx`, `ry`, `L2`, `ly`, each -1.0 to 1.0 | `rx` -0.91 to 0.90 and `ly` up to 0.88 when moved; `lx`, `ry` never moved; **`L2` stays 0.0 even with L2 held** (only its button bit is set) |
| 24-39 | `idle[16]` | **not always 0: bytes 38 and 39 vary.** With only buttons held, byte 39 equals the two button bytes XORed (L2 0x20 -> 32, L2+B -> 0x22); otherwise it varies, and no simple XOR/sum checksum fits. *Open:* what bytes 38-39 are. |

- The docs' conversion example reads `unitree_go::msg::dds_::LowState_` (it looks copied from the Go2 docs); on the H2 the message is `unitree_hg::msg::dds_::LowState_`, with the same `wireless_remote` field.
- *Open:* the doc's diagram maps each button to the physical controller; our names are only the docs' field names. Pressing each button once while recording would confirm the bit order on the real controller.

## `rt/arm_sdk` moves the arms but not the head (2026-11-26)

Unitree's own `example/h2/high_level/h2_arm_sdk_dds_example.py` (unitree_sdk2_python `814556d`), run twice on the robot, in FSM 4 (probably; the example only accepts 4 or 703). Recording: `outputs/telemetry/2026-11-26/armsdk_example_152442_eth10.jsonl.gz`.

- **The arms follow the example's stages**, short of each target as a stiffness-only command against gravity would: "zero posture" brings the elbows to 0.14-0.15 rad (target 0); "lift" gives shoulder roll ±0.27 (target ±0.35) and elbows 0.62-0.72 (target 0.52). Afterwards Unitree's controller puts them back to rest (elbows ~1.0).
- **The head doesn't move at all.** Commanded to pitch 15° (0.262 rad) and yaw 20° (0.349 rad) with kp 30, it stayed at pitch 0.052-0.062 and yaw 0.004-0.006 the whole time. Its torque didn't react either (pitch drifted slowly from -1.88 to -1.58, yaw -0.22 to -0.16, unrelated to the stages), while a kp of 30 pulling 0.2 rad would show about 6. **So the command wasn't resisted: it was ignored.** Head motors stayed in mode 1 throughout.
- Nothing else was disturbed: the legs and waist held still (L_knee 0.568-0.575, waist_yaw within ±0.006), no motor error bits, no dropped messages, `mode_pr` 0 throughout; checkup passed.
- **Setup notes:** the example needs the SDK's CRC library, which a built (non-editable) install of `unitree_sdk2py` leaves out (its `setup.py` has no `package_data`); on the Jetson the bridge's environment installs the SDK editable for that. FSM 0 refuses `arm_sdk` (the example checks first).
- *Open:* does FSM 703 hand the head to `arm_sdk`? Do Unitree's docs list which joints `arm_sdk` covers? The SDK's `LocoClient` has no head or gaze call.

## Unitree service queries: what answers in which mode (2026-11-27, 2026-12-02)

From the query-only getters in `bridge/src/h2_bridge/robot_queries.py`. `h2-doctor discovery --getters` asks them all once. The H2 `LocoClient` (our "loco" getters) asks Unitree's **`sport`** service (`LOCO_SERVICE_NAME` in the SDK), not `/api/loco`: in the 2026-11-23 scan `/api/sport` has 1 server, `/api/loco` 0 servers and 1 client (whose, unknown).

- **Normal mode (2026-11-27):** everything that's asked answers within milliseconds. CheckMode -> `{"form": "0", "name": "ai"}`; GetFsmId 0; GetArmSdkStatus True. GetBalanceMode / GetStandHeight / GetSwingHeight give error 7301. That code isn't in the SDK's list; it probably means "not available in this FSM" (*unconfirmed*). The five gears' FSM ids are in `bridge/src/h2_bridge/robot/fsm.py`.
- **Development mode (2026-12-02):** only CheckMode answers, with the same `{"form": "0", "name": "ai"}`, so it can't tell the two modes apart. Every `loco` getter fails with 3102 after the whole timeout: the SDK found nobody listening on `rt/api/sport/request` and never sent. So Unitree's walking controller ("sport" service) isn't running, which fits a mode meant for low-level control. The FSM poller gets 3102 too; the dashboard's gear row stays red with "No walking controller to ask (development mode?)" on hover, and `telemetry watch` shows `FSM no loco service`. The SDK prints `[ClientStub] send request error` once per query.
- **Confirmed 2026-12-11** (`discovery --save` in both modes, `robot_normal_145045` / `robot_dev_145405`): in development mode `/api/sport` has **0 servers** (1 in normal mode), and only CheckMode and GetVolume answer (2 of 9 getters; normal mode 6 of 9, the other 3 being the 7301 ones above). Three DDS topics are gone in development mode: `hight_map`, `rt/loco_sdk` and `rt/unitree_slam/high_rate_odometry` (the topic list goes from 107 to 105: `hight_map` has no `rt/`, so it's listed apart; nothing new appears).
- Normal mode, same day: GetAvailableFsmIds lists **12 states + 252 motion clips**: 0 Invalid, 1 Passive, 2 Protection, 3 Sit, 4 FixStand, 5 HybridPassive, 100 BeyondMimic, 502 HumanMimic, 503 HumanMimic2, 601 HybridWalk, 701 WalkNew, 703 PhaseWalk (`discovery --modes`).
- **How the gears' ids were measured (2026-11-27):** each mode was set with the remote and the FSM id read 3 times, always the same: zero torque 0, damp 1, ready 4, walk 1 601, walk 2 703.
- **502 HumanMimic and 503 HumanMimic2, asked for from Ready (2026-11-27, `motion_tests/set_fsm.py --allow-mimic`):** both answered code 0 (accepted), and the robot stayed in Ready.
- Also gone in development mode: `rt/lf/sportmodestate`'s writer (the topic stays, read by 2, sent by nobody). Seen in `discovery show robot_dev` (the catalog).
- **Not readable from Python as sent** (2026-12-11, the catalog's "not in the Python SDK" mark): `rt/lf/sportmodestate`'s writer sends `unitree_hg::msg::dds_::SportModeState_`, which `unitree_sdk2py` has no class for (only `unitree_go`'s, which one reader uses); `rt/dog_imu_raw` is `sensor_msgs::msg::dds_::Imu_`, also not in the SDK.
- *Open:* is there a query that names development mode directly? (CheckMode says "ai" in both.)

## SDK bug: a request that times out is never forgotten (found 2026-12-10, fixed 2026-12-14)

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

## Battery, main board and hand IMU fields: what's settled (2026-12-07)

Hands, battery and main board aren't in Unitree's SDK docs (see "Official LowState_ field meanings"), so these come from watching the robot with the dashboard's Telemetry tab. Its "Unknowns" section (`dashboard/src/ui/telemetry/unknowns.ts`) keeps the list of what is still open, with a guess and a test for each.

| Field | Finding | In the dashboard |
|---|---|---|
| `BmsState_.temperature` (5 values, 20-28 at rest) | **°C** | dots on a 0-100 °C track |
| `MainBoardState_.temperature` (4 values, 29-53 at rest) | **°C** | dots on a 0-100 °C track |
| `MotorState_.temperature` (body: surface and winding; hands: one per motor) | **taken as °C.** A working default, not measured against a thermometer; the docs give no unit | bars, full at 100 °C |
| `MainBoardState_.fan_state` (6 values) | **never filled in:** all six read 0 while the fans can be heard running. It isn't a fan speed we can use | hidden while all 0 |
| `MainBoardState_.value` (6 values) | **never filled in:** always 0.0 | hidden while all 0 |
| hand `IMUState_.rpy` (both hands) | **never filled in:** always `[0, 0, 0]`, while the hand's gyro and accel do change | hidden while all 0 |

- A field that is hidden while 0 shows up again by itself if it ever reads something else, so a firmware update that starts filling one in won't go unnoticed.
- **Checkup still judges none of these.** The battery and main board temperatures are now a confirmed unit, so a temperature rule is possible; it needs limits first (Unitree publishes none), which means recording what a healthy robot reaches under load.
- *Still open* (each with a test in the Unknowns section): the body IMUs' `temperature` (78-81: °C of a heated chip, or °F), the hand IMUs' `temperature` (6489-6509, probably hundredths of a °C), `MotorState_.mode` (10 on the body, 1 on the hands, 0 on the thumbs), `BmsState_.current` (probably mA, negative while discharging), `BmsState_.bmsstate` and `MainBoardState_.state` (look like status flags), the hands' `power_v` / `system_v` (~2.4, maybe tens of volts), the pressure pads' unit, `tau_est`'s unit, and `mode_machine`.

## Lidar, mapping and the extension board (2026-12-09, from the 2026-11-23 discovery scan; not checked live)

- **No raw lidar data on DDS.** The only `sensor_msgs::PointCloud2_` topic with a writer is `rt/point_in_map`, from `unitree_slam` on PC2 (`unitree-H2-pc2`, 192.168.123.162).
- **Unitree's mapping is lidar-based, and wasn't running.** `unitree_slam` (PC2) reads `rt/lio_sam_ros2/deskew/cloud_deskewed`, `.../mapping/odometry`, `.../map_local` and similar (LIO-SAM topics), but nothing writes them. The H2's `unitreeWebRTCClientMaster` reads `rt/unitree/slam_mapping/points` and `/odom`; `rt/api/slam_operate` is the request/response service. We found no stereo-camera mapping, even though Unitree's docs mention one.
- **A lidar check program runs on PC2:** `rs_lidar_cheak` (ROS 2 parameter services only). "rs" suggests a RoboSense lidar, *unconfirmed*. `rt/utlidar/range_info` (`geometry_msgs::PointStamped_`) has one reader (a python3 process on the H2) and no writer.
- **Every type involved is in the Python SDK:** `PointCloud2_`, `PointStamped_`, `Odometry_`, `HeightMap_`, `OccupancyGrid_`, `String_`.
- **Extension board ports** (from Unitree's port table): GXT30(2)-M = XT30(2+2) male, 2 power + 2 signal pins.
  - [1] battery 54-75.6 V/10 A + RS-485. **Never use it for a 9-27 V device.**
  - [2], [11] 24 V/10 A + CAN; [10] 12 V/10 A + RS-485. The signal lines go to PC2.
  - [12] gigabit RJ45 on 192.168.123.x; [15] gigabit RJ45 on 192.168.124.x.
  - USB-C [3]-[9]: USB 3.0 host, most with 5 V/2 A. They connect to PC2, or to PC3/PC4 when those optional PCs are fitted.
  - A Livox Mid-360 would fit (power on [2], data on [12], its address changed to 192.168.123.x), but needs an XT30(2+2) female adapter, which we don't have. Paused.
