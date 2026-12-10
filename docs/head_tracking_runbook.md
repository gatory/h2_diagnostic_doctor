# Head tracking: runbook

Every command for the head-tracking demo, in order, in one place. Written 2026-11-30 for the 2026-12-01 presentation.

**What it does:** the H2's head camera (one eye, sensor 0) streams to YOLO in a Docker container on the Thor. YOLO finds a person, and the head turns to keep them centred.

**Machines:** laptop (Fedora) and Thor (`unitree@172.16.68.113`). All Thor terminals use plain `ssh unitree@172.16.68.113`, **not** `ssh -X`.

---

## 0. Before you start

- [ ] Robot **hangs from the gantry, feet clear**. The demo releases Unitree's balance control.
- [ ] Someone at the **e-stop**.
- [ ] Head **near the middle** (it won't start outside yaw ±0.52 / pitch ±0.17 rad).
- [ ] Scripts copied to the Thor (laptop, from the repo root; only needed if they changed):

  ```bash
  scp -r bridge/features/head_track unitree@172.16.68.113:~/dev/h2_diagnostic_doctor/bridge/features/
  ```

## 1. Thor, terminal A: camera daemon (leave running)

Only if the Thor rebooted since the last time:

```bash
cd ~/.Unitree && ./set_i2c3.sh && cd YUSHU_4A_AGTH_G2Y_7.1 && ./load_modules.sh
```

Always:

```bash
sudo service nvargus-daemon stop; export NVCAMERA_NITO_PATH=CONFIG; sudo -E enableCamInfiniteTimeout=1 nvargus-daemon
```

✅ `=== Listening for connections...`

## 2. Thor, terminal B: camera relay (leave running)

```bash
cd ~/dev/h2_diagnostic_doctor/bridge
unset DISPLAY
uv run python camera_relay/relay.py
```

✅ `camera relay on http://0.0.0.0:8090/`. The detector (C) reads the left eye from it; the dashboard's camera window can show the same eye at the same time (one shared capture). Changed 2026-12-10: before, this step was a gst-launch stream on TCP 5000 (still works with `detect_person.py --url tcp://127.0.0.1:5000`).

## 3. Thor, terminal C: person detector (leave running)

```bash
mkdir -p ~/headtrack && cp ~/dev/h2_diagnostic_doctor/bridge/features/head_track/detect_person.py ~/headtrack/
docker run -it --rm --runtime nvidia --gpus all --network host --ipc host \
  -v ~/headtrack:/work -w /work nvcr.io/nvidia/pytorch:25.08-py3 bash
```

Inside the container (the installs are lost when the container exits, so run this every time):

```bash
pip install ultralytics && pip uninstall -y opencv-python && pip install "numpy<2" "opencv-python-headless>=4.7,<4.12"
python detect_person.py
```

✅ Once a second: `30 frames/s  people 1  ex +0.12 ey -0.30`.

## 4. Thor, terminal D: the head follows

```bash
cd ~/dev/h2_diagnostic_doctor/bridge
uv run python features/head_track/head_follow.py --dry-run     # optional: nothing sent, Ctrl-C to end
uv run python features/head_track/head_follow.py eth10         # the real thing
```

Type `follow` + Enter. Sequence: releases Unitree's control -> eases the head in (2 s) -> holds still (3 s) -> tracks.

**During the demo:** walk slowly to the robot's right, then left, then crouch. The head follows and stops when you're near the image centre. Walk out of view: it holds, then after 3 s returns to the centre.

**Stop:** **Ctrl-C** (the head goes soft at once, all motors in damping). Then type `restore` + Enter to give control back to Unitree.

Faster version (only after a calm run):

```bash
uv run python features/head_track/head_follow.py eth10 --gain-scale 1 --max-speed 0.4
```

Without moving anything (shadow mode: prints what it would do, the robot can be in any state):

```bash
uv run python features/head_track/head_shadow.py eth10
```

## 5. Optional: show it to the audience (laptop)

**What the camera sees and the head joints moving, both in our dashboard** (the bridge service runs on the Thor anyway): open the camera window (camera button in the bottom bar, or tap L1 on the controller) for the left eye; it shares the relay's capture with the detector.

```bash
cd ~/dev/Perceus/h2_diagnostic_doctor/dashboard && npm run dev
```

Then open `http://localhost:5173/?bridge=ws://172.16.68.113:8765` in Chromium.

## 6. Shut down

| Terminal | Do |
|---|---|
| D | already stopped: Ctrl-C, then `restore` |
| C | Ctrl-C, then `exit` |
| B | Ctrl-C |
| A | Ctrl-C, then `sudo service nvargus-daemon start` |

---

## If something goes wrong

| You see | Cause / fix |
|---|---|
| B: `libEGL warning: DRI3 error` then `Failed to create FrameConsumer` | the SSH session was opened with `-X`: run `unset DISPLAY` and try again (or reconnect without `-X`) |
| B's log: `no picture: ...Connection refused` | the Argus daemon in A isn't running: start step 1 again |
| C: `Can't open http://127.0.0.1:8090/head/0` | the relay in B isn't running, or the left eye failed: see B's log, or `curl -s localhost:8090/health` |
| C: `libxcb.so.1` or a NumPy 1.x/2.x error | the pip line in step 3 wasn't run (or failed): run it again |
| D: `Not starting: the head rests at ... outside the test range` | move the head near the middle (robot in damping), then run again |
| D: `No rt/lowstate received` | wrong interface or robot network down: check `eth10` |
| D: `STOP (rt/lowstate silent ...)` / `motor error bits` / `beyond its measured stops` | a safety stop: the head is soft. Find out why before running again |
| D: the head doesn't move, lines say `no person` | check C is printing `people 1`; stand in front of the head camera |
| D: the head moves the wrong way | Ctrl-C at once; the directions were confirmed 2026-11-30, so check the camera is sensor 0 and nothing was changed in `tracking.py` |

Details if needed: `bridge/features/head_track/README.md` (scripts and safety rules), `docs/cameras.md` (cameras).
