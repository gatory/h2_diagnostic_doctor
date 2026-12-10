# Camera relay

The H2's cameras as MJPEG over HTTP, for the dashboard's floating camera window, head tracking (`features/head_track/`) and the bridge's camera check. Runs on the Thor. Standalone: never imported by `h2_bridge`, and it only reads cameras (it sends nothing to the robot). Plan and background: `docs/cameras.md`.

| Path | Camera | Captured by |
|---|---|---|
| `/head/0`, `/head/1` | head stereo eyes (Argus sensors 0, 1), 640 x 496 @ 30 | `gst-launch-1.0` on the Thor (GPU scale, hardware JPEG) |
| `/wrist/0`, `/wrist/1` | wrist cameras (PC2 `/dev/video0`, `/dev/video2`), 640 x 480 @ 15 | `ffmpeg` on PC2 over SSH (copies the camera's own JPEGs) |
| `/` | test page with all four | |
| `/cameras` | JSON: the cameras and how many viewers each has | |
| `POST /check` | health check: opens each camera for about 2 s (sharing it if someone watches) and answers with the numbers below; the four run at the same time | |
| `/health` | the last check's numbers, or live ones for a camera being watched; never opens a camera | |

- **Shared:** one capture per camera, however many viewers. Each viewer gets the newest pictures (a slow one skips pictures instead of falling behind). So the dashboard, head tracking and the camera check can all use the left eye at once.
- **On demand:** a capture starts with its first viewer and stops 3 s after its last one leaves (a quick off/on doesn't restart it). A new capture waits until the old one has let go of the device.
- **Stuck or vanished:** a capture that sends nothing for 5 s is stopped; a viewer that takes no data for 10 s is dropped.
- If a capture can't start, the viewer gets `503` with the program's error (for example, the Argus daemon isn't running).
- Ctrl-C or SIGTERM (systemd) stops all captures.

**Health numbers per camera** (the relay only measures; the bridge's checkup rule judges): `ok` (pictures arrive), `fps`, `width` / `height` (from the JPEG header), `frozen` (the last 5 pictures identical byte for byte), `jpeg_kb` (average size, to learn what a covered lens looks like; not judged yet), `error` (the capture program's last error line), `watched`, `from` (`check` or `live`), `checked_at`, `requested_fps`.

**Fake faults** for testing the check off the robot: `--fake --fake-fault head/1=freeze --fake-fault wrist/1=fail` (also `slow`: 5 fps). `--check` runs one check when the relay starts.

## Run

From `bridge/`:

```bash
uv run python camera_relay/relay.py            # on the Thor
uv run python camera_relay/relay.py --fake     # anywhere: a test pattern per camera (needs ffmpeg)
```

Then open `http://<thor>:8090/` in a browser.

**Before the head eyes work:** do the camera bring-up and start the Argus daemon (`docs/cameras.md`, "Bring-up"). Run the relay from a terminal without `DISPLAY` (plain `ssh`, not `ssh -X`).

**Before the wrists work:** the Thor needs SSH to PC2 without a password (`ssh-copy-id unitree@192.168.123.162`). Use `--pc2` for a different target.

## Robot test

Works on the robot (2026-12-10): all four cameras, no visible delay, PC2's ffmpeg ~0 % CPU. `/head/0` and `/wrist/0` are the robot's left. Sharing and the health check (2026-12-10) are tested with `--fake` only. Still to check:
1. Head: `nvjpegenc` + `multipartmux` output shows in a browser.
2. Wrist: ffmpeg on PC2 has `-boundary_tag` (older ffmpeg versions don't).
3. After a viewer leaves, the camera is free again (connect a second time), and a second viewer takes over cleanly (Argus lets go of the sensor before the new capture opens it).
4. CPU use of each capture (`top`).
