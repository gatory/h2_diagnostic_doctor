# Head tracking (sanity check)

The head follows a person seen by the head camera. Started as a throwaway experiment; now one of the robot's features (`bridge/features/`).

| File | Runs where | Does |
|---|---|---|
| `detect_person.py` | in the PyTorch container | reads the left eye from the camera relay (`http://127.0.0.1:8090/head/0`, shared with the dashboard), YOLO finds people, sends the tracked person's offset from the image centre over UDP (127.0.0.1:5600). Reads only. |
| `head_shadow.py` | on the host (bridge venv) | **shadow mode**: receives the offsets and prints the head targets it *would* command. Sends nothing to the robot; with an interface it only reads `rt/lowstate`. |
| `head_follow.py` | on the host (bridge venv) | **gantry test**: the head really follows the person. Releases Unitree's motion control, all other motors in damping; uses `head_lowcmd.py`'s `HeadTest`. Ctrl-C = stop. |
| `tracking.py` | (imported) | the control logic: signs, gains, deadband, range, hold/return rules. Shared with the later gantry script. |

Not part of `h2_bridge` and never imported by it.

## Shadow mode, step by step (on the Thor)

Four terminals. Copy this folder to the Thor first (it's in the repo at `bridge/features/head_track/`).

1. **A: camera daemon** (bring-up first if the Thor rebooted; see `docs/cameras.md`):
   `sudo service nvargus-daemon stop; export NVCAMERA_NITO_PATH=CONFIG; sudo -E enableCamInfiniteTimeout=1 nvargus-daemon`
2. **B: the camera relay** (`cd ~/dev/h2_diagnostic_doctor/bridge; unset DISPLAY; uv run python camera_relay/relay.py`). It shares the left eye, so the dashboard's camera window and the camera check can watch while head tracking runs. The old way still works: a gst-launch stream on TCP 5000 and `--url tcp://127.0.0.1:5000`.
3. **C: the detector in the container.** The container only sees `~/headtrack` (mounted as `/work`), so copy the detector there first; the pip installs are lost when the container exits:

   ```bash
   mkdir -p ~/headtrack && cp ~/dev/h2_diagnostic_doctor/bridge/features/head_track/detect_person.py ~/headtrack/
   docker run -it --rm --runtime nvidia --gpus all --network host --ipc host \
     -v ~/headtrack:/work -w /work nvcr.io/nvidia/pytorch:25.08-py3 bash
   pip install ultralytics && pip uninstall -y opencv-python \
     && pip install "numpy<2" "opencv-python-headless>=4.7,<4.12"
   python detect_person.py --save-every 30
   ```

   It prints frames per second and the person's offset once a second; `latest.jpg` shows the boxes.
4. **D: shadow mode** (from `bridge/` in the repo on the Thor):

   ```bash
   uv run python features/head_track/head_shadow.py eth10
   ```

**Check the directions:** stand to the camera's right -> the line must say `yaw ... RIGHT`; left -> `LEFT`; crouch -> `pitch ... DOWN`. The robot's convention is confirmed (2026-11-30, head moved by hand): positive yaw = left, positive pitch = down, matching `YAW_SIGN` / `PITCH_SIGN` in `tracking.py`.

**Limits (`tracking.py`):** the hard stops are the tighter of the spec (`robot/joints.py`) and the stops measured on our robot (`MEASURED_STOPS`: yaw -1.73..+1.74, pitch -0.58..+0.84), so yaw -1.73..+1.74 and pitch -0.5236..+0.838. A target is always clamped inside them by 0.15 rad and inside the test range (yaw ±0.52, pitch ±0.17): nothing beyond is ever produced. If the head's measured angle is beyond a hard stop (or not a number), `decide()` returns STOP instead of a target. A detection with an offset that isn't a number or is outside -1..1 is ignored (hold).

## Gantry test (the head moves)

**Before:** the robot hangs from the gantry with its feet clear; someone at the e-stop; the head near the middle (it refuses to start outside yaw ±0.52 / pitch ±0.17). Try `--dry-run` first if you changed anything.

1. Terminals A, B, C exactly as in shadow mode (daemon, head stream, `detect_person.py` in the container).
2. **D:** from `bridge/`:

   ```bash
   uv run python features/head_track/head_follow.py eth10        # gain scale 0.5, max 0.2 rad/s
   ```

   Type `follow` + Enter. It releases Unitree's control, eases the head's stiffness in where it is (2 s), holds still (3 s), then tracks. The lines show what it sees, the command and the actual head angles.
3. **Watch:** step slowly to the robot's right: the head turns right and stops when you're near the image centre. Same left, then crouch. Walk away: it holds, and after 3 s returns to the centre.
4. **Stop:** Ctrl-C (head goes soft at once, all motors damping). Then type `restore` + Enter to give control back to Unitree, or Enter to leave it released and restore it from the remote/app.
5. **When it's calm:** `--gain-scale 1 --max-speed 0.4` (the most allowed).

It stops by itself (head soft) on: `rt/lowstate` silent 0.1 s, a head motor error bit, the head outside `head_lowcmd.py`'s range or beyond the measured stops, or a command outside the allowed range (impossible by construction; it's the last check before sending). A stalled detector only makes it hold.
