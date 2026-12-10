# Camera relay

The H2's cameras as MJPEG over HTTP, for the dashboard's floating camera window. Runs on the Thor. Standalone: never imported by `h2_bridge`, and it only reads cameras (it sends nothing to the robot). Plan and background: `docs/cameras.md`.

| Path | Camera | Captured by |
|---|---|---|
| `/head/0`, `/head/1` | head stereo eyes (Argus sensors 0, 1), 640 x 496 @ 30 | `gst-launch-1.0` on the Thor (GPU scale, hardware JPEG) |
| `/wrist/0`, `/wrist/1` | wrist cameras (PC2 `/dev/video0`, `/dev/video2`), 640 x 480 @ 15 | `ffmpeg` on PC2 over SSH (copies the camera's own JPEGs) |
| `/` | test page with all four | |
| `/cameras` | JSON: the cameras and which are being watched | |

- **On demand:** a capture starts when a viewer connects and stops when it leaves (or when the capture sends nothing for 5 s).
- **One viewer per camera, the newest wins:** a new viewer stops the old stream and takes the camera over (otherwise a browser that vanished without closing its connection would keep the camera busy). A camera device can only be used by one program at a time, so the head-tracking stream (`features/head_track/`) and the relay can't both use the same head eye.
- If a capture can't start, the viewer gets `503` with the program's error (for example, the Argus daemon isn't running).
- Ctrl-C or SIGTERM (systemd) stops all captures.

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

Works on the robot (2026-12-10): all four cameras, no visible delay, PC2's ffmpeg ~0 % CPU. `/head/0` and `/wrist/0` are the robot's left. Still to check:
1. Head: `nvjpegenc` + `multipartmux` output shows in a browser.
2. Wrist: ffmpeg on PC2 has `-boundary_tag` (older ffmpeg versions don't).
3. After a viewer leaves, the camera is free again (connect a second time), and a second viewer takes over cleanly (Argus lets go of the sensor before the new capture opens it).
4. CPU use of each capture (`top`).
