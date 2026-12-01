# Checklist

Backlog as of **2026-11-30**. Phase 2 (bridge) ends 2026-12-06; the dashboard phase starts 2026-12-07.
Tick items off as they're done; add the date when you tick or add one.

## Bridge service on the Thor (`docs/deploy.md`)

- [x] Install `h2-doctor.service` and enable it at boot (2026-11-30)
- [x] Dashboard connects from the laptop: `http://localhost:5173/?bridge=ws://172.16.68.113:8765` (2026-11-30)
- [ ] Reboot test: `sudo reboot`, then `systemctl status h2-doctor` shows it came up by itself
- [ ] **Fix the CPU cost**: 39-50 % of one core even with no viewer (goal: under ~5 %). py-spy: `msg_to_dict` ~21 %, CycloneDDS decoding ~9 %, JSON for a connected browser ~7 %, checkup ~2 %.
  - [ ] Measure true idle first (no dashboard open, 60 s CPU block)
  - [ ] Cache field names per class in `utils/msg_to_dict.py`, then measure
  - [ ] Subscribe to DDS only while a browser is connected (idle ~0 %), then measure
  - [ ] If still too high: `--rate 10` in the service's `ExecStart`
  - Set aside: raw DDS to the browser + checkup in the browser; moving the bridge to another onboard PC (only if the Thor gets busy; never Unitree's control PC)

## FSM state in the dashboard

- [x] FSM ids mapped: Zero 0, Damp 1, Ready 4, Walk 1 601, Walk 2 703 (`robot/fsm.py`, branch `chore/fsm_probe`)
- [ ] Merge `chore/fsm_probe` into main
- [ ] FSM poller: `GetFsmId` at ~1 Hz on the live source, as messages on a pseudo-topic (so recordings keep it), into the Snapshot and the server message as `{id, name, gear}`
- [ ] `FSMStateBlock` reads it instead of `?fsm=` (red outline when the robot doesn't answer)
- [ ] Optional: try the untested core states with `motion_tests/set_fsm.py` (2 Protection, 3 Sit, 5 HybridPassive, 701 WalkNew), on the gantry

## Cameras (`docs/cameras.md`)

- [x] Find the cameras: head stereo on the Thor (Argus sensors 0 + 1), two wrist cameras on PC2 (`/dev/video0`, `/dev/video2`) (2026-11-30)
- [x] Stream both head eyes to a laptop (H.264 over TCP, ports 5000/5001) (2026-11-30)
- [ ] Which head sensor is the left eye; which PC2 device is the left wrist (cover one lens)
- [ ] Optional: test the side-by-side `nvcompositor` stream
- [ ] Dashboard cameras, phase 1 (plan in `docs/cameras.md`):
  - [ ] 1. SSH from the Thor to PC2 without a password
  - [ ] 2. Wrist MJPEG by hand through SSH into a file
  - [ ] 3. Head MJPEG by hand (`nvjpegenc` + `multipartmux`)
  - [ ] 4. Camera relay prototype on the Thor (port 8090); decide where it lives (proposal `bridge/camera_relay/`)
  - [ ] 5. Dashboard camera panel (four `<img>` tiles)
  - [ ] 6. Camera bring-up and relay as boot services; check whether the normal `nvargus-daemon` service is enough
- [ ] Only if images look wrong: fix the owner of `/var/nvidia/nvcam/settings/camera_overrides.isp` (ignored now)
- Later, if wanted: camera health as a checkup rule

## Head tracks a person (YOLO + head camera, sanity check, throwaway)

- [x] Plan: one head eye -> YOLO (person) -> P-control of head yaw/pitch over `rt/lowcmd`, gantry only, safety from `motion_tests/head_lowcmd.py` (2026-11-30)
- [x] Gave up on PyTorch in a venv on the Thor (missing NVPL/CUDA libraries one after another); using NVIDIA's PyTorch container instead (2026-11-30)
- [x] Docker + NVIDIA runtime installed on the Thor (kept for later, e.g. TensorRT) (2026-11-30)
- [x] Container `nvcr.io/nvidia/pytorch:25.08-py3` runs on the GPU: torch 2.8.0 nv25.08, CUDA 13.0, "NVIDIA Thor" (2026-11-30)
- [x] YOLO in the container detects people in the head stream (`tcp://127.0.0.1:5000`), ~12 ms/frame (2026-11-30)
- [x] Scripts written: `bridge/motion_tests/head_track/` (detect_person.py, head_shadow.py, tracking.py, README) (2026-11-30)
- [x] Head convention confirmed by hand: +yaw = left, +pitch = down; measured stops yaw -1.73..+1.74, pitch -0.58..+0.84; tracking.py never targets beyond them (2026-11-30)
- [ ] Shadow mode on the Thor: head targets printed only, check the directions
- [ ] Gantry test: real head commands, small gain, narrow range
- [ ] Clean up afterwards: `~/venvs/headtrack`, the container image

## Future

- [ ] Learn TensorRT: export YOLO to ONNX/TensorRT and run it with TensorRT on the Thor (part of JetPack; faster, no PyTorch needed at run time)

## Foxglove trial (branch `spike/foxglove`, paused)

- [x] Foxglove web app connects; `/snapshot` and `/joint_states` arrive (2026-11-30)
- [ ] 3D robot still in pieces and not moving: retest with the timestamp fix and the URDF layer's joint-states topic set to `/joint_states`
- [ ] Verdict on the criteria (3D, plots, checkup verdicts without an extension, operator use, offline/no login, replay scrubbing); likely outcome: Foxglove for digging into data, our dashboard for checkup
- [ ] Optional: try Lichtblick with the same bridge code

## Joint limits (paused, `robot/joints.py`)

- [x] Hip roll: measured hard stops (merged)
- [ ] L_knee min stop -0.118 vs R -0.070 (spec -0.087): possible zero offset; hold both knees at the full-bend stop and compare
- [ ] R_hip_yaw min stopped at -2.043 (L reaches -2.836): probably blocked; push again before changing
- [ ] Still to record: ankles (4/5, 10/11), wrists (19-21, 26-28), head stops (measured 2026-11-30: yaw -1.73/+1.74, pitch up -0.58 (spec -0.5236), down +0.84 (spec 0.838); decide whether robot/joints.py takes them), fingers, remote. Waist skipped (keep the preset, marked unverified)

## Housekeeping

- [ ] Commit the new docs: `docs/cameras.md`, `docs/vendor/camera_driver_readme.md`, `docs/checklist.md`, the `docs/README.md` index
- [ ] Move or delete `cam0.jpg` / `cam1.jpg` from the repo root (a person is in them: don't commit)
- [ ] Delete `bridge/hello_foxglove.py` if it's still around
