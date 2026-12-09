# Cameras

Where the H2's cameras are and how to look at them by hand. Found on 2026-11-30 by testing on the robot; nothing in `h2_bridge` reads cameras yet. Reading a camera changes nothing on the robot, but a camera device can usually be used by only one program at a time: check that no Unitree process is using it first (`ps aux | grep -iE "camera|video|gst|ffmpeg"`).

## Summary

| Camera | Computer | Device | Formats | How to read it |
|---|---|---|---|---|
| Head, stereo (Astra S56, RAW) | Jetson Thor | Argus sensors 0 and 1 (`/dev/video0`, `/dev/video1`) | one mode: 2560 x 1984 @ 30 fps | `nvarguscamerasrc sensor-id=0/1` (needs `nvargus-daemon`) |
| Wrist cameras (two, "Abham Image", USB `1c45:6200`) | PC2 (`unitree-H2-pc2`, 192.168.123.162) | `/dev/video0` and `/dev/video2` (`video1`/`video3` are their metadata nodes) | MJPEG up to 2688 x 1520; YUYV up to 1920 x 1080 | `ffplay` / `v4l2src` like a webcam |
| Thor ports cam_2, cam_3 | Jetson Thor | `/dev/video2`, `/dev/video3` | driver set up for SHF3L (YUV) | nothing connected ("Signal lost") |

*Open:* which head sensor is the left eye (cover one lens while streaming both, below), and which of PC2's `video0`/`video2` is the left wrist.

## Head stereo camera (Thor)

- **Hardware:** a GMSL2 adapter board with 4 camera ports. Driver package and its readme: `~/.Unitree/YUSHU_4A_AGTH_G2Y_7.1/` on the Thor, copy in [vendor/camera_driver_readme.md](vendor/camera_driver_readme.md). Driver version (`v4l2-ctl -d /dev/video0 -C version`): `linux-38.4-jetpack-7.1_S56C_SHF3L_Date20260519_V1.1`, so S56 stereo on cam_0 + cam_1 and SHF3L YUV cameras on cam_2/cam_3.
- **RAW sensors go through NVIDIA Argus**, which runs the image processing (exposure, colour). That's why sensors 2 and 3 fail in Argus (`Unknown SCF Ae mode: 0`): they're set up as YUV cameras, read with `v4l2src`, and none is plugged in anyway.
- **Images:** very wide fisheye (curved lines, dark corners); each frame is one view, not two side by side. Colours look a bit flat, maybe because the ISP override file is ignored (see below).
- **Don't run the readme's install steps** (`generate_camera_overlay.py`, `install.sh`, `jetson-io.py`, editing `extlinux.conf`): they change the kernel and device tree, which Unitree has already set up.

### Bring-up (after each boot)

```bash
cd ~/.Unitree && ./set_i2c3.sh
cd ~/.Unitree/YUSHU_4A_AGTH_G2Y_7.1 && ./load_modules.sh
```

Then, in a terminal of its own, run the camera daemon by hand (from the vendor readme; there is no `CONFIG` folder, so that variable does nothing):

```bash
sudo service nvargus-daemon stop
export NVCAMERA_NITO_PATH=CONFIG
sudo -E enableCamInfiniteTimeout=1 nvargus-daemon      # leave it running; Ctrl-C stops it
```

When done: Ctrl-C, then `sudo service nvargus-daemon start` to bring back the normal service.

### Test and save a frame (works over SSH, no window)

```bash
# 60 frames thrown away: ends with "Got EOS" (the CANCELLED error at shutdown is harmless)
gst-launch-1.0 -e nvarguscamerasrc sensor-id=0 num-buffers=60 \
  ! 'video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1' ! fakesink

# one JPEG (the last of 30 frames, after auto-exposure settles)
gst-launch-1.0 -e nvarguscamerasrc sensor-id=0 num-buffers=30 \
  ! 'video/x-raw(memory:NVMM),width=2560,height=1984' ! nvjpegenc \
  ! multifilesink location=cam0.jpg max-files=1
```

### Daemon messages that are normal

- `Could not map module to ISP config string` / `No module data found`: NVIDIA's list doesn't know these sensors; it falls back to the config file.
- `CheckOverridesPermissions: Error: override file [/var/nvidia/nvcam/settings/camera_overrides.isp] has non-root:root owner`: the tuning override is ignored because of its owner. Not changed so far (Unitree set it up this way); fix only if images look wrong (`sudo chown root:root` + `chmod 0644`).
- `Connection refused` in the client: the daemon isn't running (e.g. stopped with Ctrl-C).

### Stream both eyes to a laptop (works, 2026-11-30)

Each eye is scaled to half size (1280 x 992), compressed to H.264 by the Thor's hardware encoder (`nvv4l2h264enc`, almost no CPU), and served over TCP, one port per eye: sensor 0 on 5000, sensor 1 on 5001. TCP because the laptop and the Thor are on different subnets (laptop 172.16.108.x, Thor 172.16.68.113); the laptop connects out, so its firewall doesn't get in the way.

You need three terminals: **A** and **B** are SSH sessions on the Thor (plain `ssh`, **not** `ssh -X`, see the pitfall below), **C** is on the laptop.

**1. Thor, terminal A: bring-up and daemon** (skip the first two lines if the Thor hasn't rebooted since the last bring-up):

```bash
cd ~/.Unitree && ./set_i2c3.sh
cd ~/.Unitree/YUSHU_4A_AGTH_G2Y_7.1 && ./load_modules.sh
sudo service nvargus-daemon stop
export NVCAMERA_NITO_PATH=CONFIG
sudo -E enableCamInfiniteTimeout=1 nvargus-daemon     # wait for "Listening for connections...", leave running
```

**2. Thor, terminal B: check the hardware encoder exists** (prints `Factory Details:`):

```bash
gst-inspect-1.0 nvv4l2h264enc | head -3
```

**3. Thor, terminal B: stream both eyes** (one process, two independent chains; a new element after a gap starts the second chain):

```bash
unset DISPLAY   # only needed if this session was opened with ssh -X
gst-launch-1.0 \
  nvarguscamerasrc sensor-id=0 ! 'video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1' \
    ! nvvidconv ! 'video/x-raw(memory:NVMM),width=1280,height=992' \
    ! nvv4l2h264enc bitrate=4000000 insert-sps-pps=true idrinterval=30 \
    ! h264parse ! mpegtsmux ! queue ! tcpserversink host=0.0.0.0 port=5000 \
  nvarguscamerasrc sensor-id=1 ! 'video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1' \
    ! nvvidconv ! 'video/x-raw(memory:NVMM),width=1280,height=992' \
    ! nvv4l2h264enc bitrate=4000000 insert-sps-pps=true idrinterval=30 \
    ! h264parse ! mpegtsmux ! queue ! tcpserversink host=0.0.0.0 port=5001
```

It should reach `Setting pipeline to PLAYING ...` and keep running quietly until a viewer connects. For one eye only, keep just the first chain.

**4. Laptop, terminal C: check the decoder and that the ports are reachable** (one-time setup on Fedora: `sudo dnf install gstreamer1-plugin-openh264`):

```bash
gst-inspect-1.0 openh264dec | head -3        # prints Factory Details:
nc -zv 172.16.68.113 5000                    # "Connected to 172.16.68.113:5000"
nc -zv 172.16.68.113 5001
```

**5. Laptop, terminal C: watch** (two windows, one per eye; the picture appears within about a second, at the next full frame, sent every 30 frames by `idrinterval=30`):

```bash
gst-launch-1.0 \
  tcpclientsrc host=172.16.68.113 port=5000 ! tsdemux ! h264parse ! openh264dec ! videoconvert ! autovideosink sync=false \
  tcpclientsrc host=172.16.68.113 port=5001 ! tsdemux ! h264parse ! openh264dec ! videoconvert ! autovideosink sync=false
```

`sync=false` shows each frame as soon as it arrives (less delay). If `tsdemux` or `h264parse` is missing: `sudo dnf install gstreamer1-plugins-bad-free`.

**6. Clean up:** Ctrl-C the viewer (C) and the stream (B); Ctrl-C the daemon (A), then `sudo service nvargus-daemon start`.

#### Pitfalls

- **`libEGL warning: DRI3 error` then `Failed to create FrameConsumer`, pipeline ends after ~0.3 s:** the SSH session has `DISPLAY` set (`ssh -X`), so the camera source tries to use the laptop's forwarded screen instead of the Thor's GPU. `unset DISPLAY`, or use plain `ssh` for the Thor terminals.
- **`Connection refused` from Argus:** the daemon (terminal A) isn't running.
- **`Pipeline construction is invalid, please add queues`:** only a warning; the `queue` before `tcpserversink` removes it.

#### Both eyes side by side in one stream (not tested)

`nvcompositor` can put the two eyes into one 2560 x 992 picture: one stream for both eyes, kept in step, handier for the dashboard later. Check it exists first (`gst-inspect-1.0 nvcompositor | head -3`); view it with the one-window viewer on port 5000.

```bash
unset DISPLAY
gst-launch-1.0 nvcompositor name=comp sink_0::xpos=0 sink_0::width=1280 sink_0::height=992 \
                                     sink_1::xpos=1280 sink_1::width=1280 sink_1::height=992 \
    ! 'video/x-raw(memory:NVMM),width=2560,height=992' ! nvvidconv \
    ! nvv4l2h264enc bitrate=8000000 insert-sps-pps=true idrinterval=30 \
    ! h264parse ! mpegtsmux ! queue ! tcpserversink host=0.0.0.0 port=5000 \
  nvarguscamerasrc sensor-id=0 ! 'video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1' ! nvvidconv ! comp.sink_0 \
  nvarguscamerasrc sensor-id=1 ! 'video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1' ! nvvidconv ! comp.sink_1
```

One eye on a laptop: `gst-launch-1.0 tcpclientsrc host=172.16.68.113 port=5000 ! tsdemux ! h264parse ! openh264dec ! videoconvert ! autovideosink sync=false`.

## Wrist cameras (PC2)

- **Hardware:** one USB device, `1c45:6200 HHWei Technology "Abham Image"` (a generic UVC camera board, USB 2.0), with **two cameras** behind it: four `/dev/video*` nodes, all named "Abham Image". `/dev/video0` and `/dev/video2` each show one wrist.
- **Use MJPEG.** By default `ffplay` picks uncompressed YUYV at 1920 x 1080, which USB 2.0 can only carry at **5 fps**. MJPEG sizes: 2688x1520, 2560x1440, 1920x1080, 1600x1200, 1280x960, 1280x720, 960x540, 800x600, 640x480. YUYV: 1920x1080, 1280x720, 800x600, 640x480.
- **Reaching PC2:** it's on the robot's internal network (`ssh unitree@192.168.123.162` from a computer on that network). PC2 is Unitree's computer (x86_64, Ubuntu 22.04): install nothing on it unless needed (`v4l-utils` isn't there; `ffmpeg` is).

```bash
ls /dev/video*; cat /sys/class/video4linux/video*/name      # devices and their names
ffmpeg -hide_banner -f v4l2 -list_formats all -i /dev/video0  # formats and sizes

# view (with ssh -X: fine for a quick look, laggy because frames travel uncompressed)
ffplay -fflags nobuffer -flags low_delay -framedrop \
  -f v4l2 -input_format mjpeg -video_size 1280x720 -framerate 30 /dev/video0   # or /dev/video2
```

## Plan: cameras in the dashboard (phase 1, decided 2026-11-30, not built)

**Goal:** view only, for people in the lab: the two head eyes and the two wrists as live tiles in the dashboard. Camera health (is it there, frame rate) can come later as a checkup rule; not part of this.

**Terms**
- **MJPEG over HTTP:** the server answers one HTTP request with an endless series of JPEGs (content type `multipart/x-mixed-replace`). A browser shows it with a plain `<img src="...">`, no player code. Simple, but each frame is a whole picture, so it needs more bandwidth than H.264. Fine on the lab network.
- **Camera relay:** a small program on the Thor that the browser asks for a camera. It starts that camera's capture when the first viewer connects and stops it when the viewer leaves, and passes the JPEGs on.

### Decisions

- **MJPEG over HTTP for all four cameras**, small: head 640 x 496 (a quarter of 2560 x 1984), wrists 640 x 480, about 15 fps. Roughly 0.5-1 MB/s per camera. WebRTC (e.g. MediaMTX) only as phase 2, if bandwidth or delay turn out to be a problem.
- **On demand only.** A camera device can be used by one program at a time, so nothing holds a camera while nobody is watching.
- **Video never goes through `h2_bridge`** (it would add to the bridge's CPU problem, see the to-do). The relay is a separate program and a separate service; the dashboard talks to it directly.
- **Head eyes (Thor):** the relay runs a GStreamer pipeline per eye: `nvarguscamerasrc` -> `nvvidconv` (scale) -> `nvjpegenc` (hardware JPEG encoder) -> `multipartmux` -> stdout.
- **Wrists (PC2):** the camera already sends MJPEG, so ffmpeg (already installed on PC2) only passes the JPEGs on (`-c:v copy`), asking the camera for 640 x 480 itself, so nothing is decoded or scaled: a few % of a core. The relay starts it **over SSH** (`ssh unitree@192.168.123.162 'ffmpeg ... -f mpjpeg -'`) and reads its output. Nothing keeps running on PC2 between views and nothing is installed there; the only change on PC2 is the Thor's SSH key in `~/.ssh/authorized_keys`. (Also solves reachability: the laptop can't reach PC2, the Thor can.)
- **Relay:** on the Thor, one HTTP port (proposal: 8090), paths `/head/0`, `/head/1`, `/wrist/0`, `/wrist/1`. A small standalone Python script (standard library HTTP server, one subprocess per stream), run as its own systemd service. Where it lives is still to decide: proposal `bridge/camera_relay/`, standalone like `motion_tests/` and never imported by `h2_bridge`.
- **Dashboard:** a camera panel with four `<img>` tiles pointing at the relay (address from the page URL, like `?bridge=`). Closing the panel removes the `<img>`s; the browser closes the connections and the relay stops the captures. Browsers allow about 6 open HTTP connections per host, so 4 streams fit.

### Test steps, in order (each must work before the next)

1. **Thor -> PC2 SSH without a password** (on the Thor): `ssh-keygen` if there's no key yet, then `ssh-copy-id unitree@192.168.123.162`; `ssh unitree@192.168.123.162 true` must not ask for a password.
2. **Wrist stream by hand** (on the Thor): one wrist's MJPEG through SSH into a file, then look at it:

   ```bash
   timeout 5 ssh unitree@192.168.123.162 'ffmpeg -loglevel error -f v4l2 -input_format mjpeg \
     -video_size 640x480 -framerate 15 -i /dev/video0 -c:v copy -f mpjpeg -' > wrist0.mjpeg
   ls -l wrist0.mjpeg      # a few MB for 5 s
   ```

   Check that the camera is freed afterwards (run it again: no "Device busy").
3. **Head stream by hand** (Thor, daemon running): the same idea with GStreamer (to test: whether `nvarguscamerasrc` accepts 15 fps, otherwise add `videorate`):

   ```bash
   unset DISPLAY
   timeout 5 gst-launch-1.0 -q nvarguscamerasrc sensor-id=0 \
     ! 'video/x-raw(memory:NVMM),width=2560,height=1984,framerate=30/1' \
     ! nvvidconv ! 'video/x-raw(memory:NVMM),width=640,height=496' \
     ! nvjpegenc ! multipartmux boundary=frame ! fdsink > head0.mjpeg
   ```

4. **Relay prototype** on the Thor: serves the four paths, starts/stops the subprocesses per viewer. First version: one viewer per camera (sharing one capture between several viewers comes later). Test by opening `http://172.16.68.113:8090/head/0` straight in Chromium.
5. **Dashboard camera panel** with the four tiles.
6. **Boot:** the camera bring-up (`set_i2c3.sh`, `load_modules.sh`) and the relay as systemd services. *Open:* does the normal `nvargus-daemon` service work, or does it need the readme's settings (`enableCamInfiniteTimeout=1`)? Test by capturing with only the normal service running.

**Measure along the way:** Thor CPU of the relay and pipelines (step 4, `top`), PC2 CPU of ffmpeg (step 2), and the delay as seen in the dashboard.

## Unitree stereo/depth service (not on this robot yet, checked 2026-12-09)

Unitree's H2 SDK guide, page "Bilateral Data Stream Acquisition Interface" (updated 2026-11-26), describes a service on PC1 that streams the head stereo pair and a **depth map**. **Our robot's firmware doesn't have it**: `robot_state`'s service list has no "Stereo patch PC1" or other stereo/depth service. The guide says to ask Unitree support for an upgrade in that case. Until then this section is only the plan.

### What the service provides

| Stream | How | Format |
|---|---|---|
| Right eye, full size, not undistorted | RTP/H.264 over **UDP 5002**, pushed to one receiver | 1920 x 1080 @ 15 fps |
| Left eye | RTP/H.264, **UDP 5004** | 544 x 448 @ 10 fps |
| Right eye | RTP/H.264, **UDP 5006** | 544 x 448 @ 10 fps |
| Depth | **TCP 192.168.123.161:5000**, the receiver connects | 544 x 448 @ 10 fps, 16-bit, millimetres |

- **Receiver IP:** the video goes to one address only, default `192.168.123.170`. Set it with `curl "http://192.168.123.161:9080/set?ip=<receiver>"` (or the page at `http://192.168.123.161:9080/`), then restart the service.
- **`video_hub` must be stopped first**, because it probably uses the same cameras. Only do that when starting this service; on its own it gives nothing and stops the app's camera view.
- **Unitree's depth client** (`unitree-dep-img`, x86 `.deb`) writes the frames into a fake camera, `/dev/video-dep` (`v4l2loopback`), for `ffplay` and their `depth16_show.py`. We don't need it: the protocol is simple (C source in `/opt/dep_img_send/` on the lab Ubuntu PC, 172.16.68.6). Each frame is a header starting with the magic `'Y16 '` (0x59313620), with width, height and a sequence number, then width x height `uint16` pixels in mm (487,424 bytes for 544 x 448). Read it directly over TCP; it works on the Thor (ARM) too.

### Where it has to run: the Thor

- **PC1 (`.161`) is locked** (no SSH) and only exposes services. The Thor's `eth10` (`192.168.123.163`) reaches it (ping, DDS).
- **The lab PC's robot cable doesn't:** its USB Ethernet port (`192.168.123.170`, the service's default receiver) reaches PC2 and the Thor but not PC1, and sees no DDS traffic.
- So the receiver IP becomes the Thor, `192.168.123.163`, and the depth reader runs there. Like the other video, it goes through the camera relay, not `h2_bridge` (see the plan above).

### Switching services: `RobotStateClient` (instead of the app)

`unitree_sdk2py.go2.robot_state.robot_state_client.RobotStateClient`: `ServiceList()` (read-only) and `ServiceSwitch(name, on)`. It answers from the Thor on `eth10`; wait ~1.5 s after `Init()` (DDS discovery) or calls fail with 3102.

- **`status`: 0 = running, 1 = stopped** (`basic_service`, `robot_state`, `vui_service` all show 0).
- **`protect=1`:** can't be switched (`basic_service`, `robot_state`, `webrtc_bridge`, `webrtc_signal_server`).
- On 2026-12-09, 27 services; stopped: `auto_test_arm`, `auto_test_low`, `ota_box`, `shoujuan_service`. `video_hub` running.

### Steps once Unitree's update is in

1. `ServiceList()` again: find the stereo service's exact name.
2. `ServiceSwitch("video_hub", False)`, then switch the stereo service on.
3. `curl "http://192.168.123.161:9080/set?ip=192.168.123.163"`, restart the stereo service.
4. On the Thor: check the RGB streams (the guide's `udpsrc port=5002 ! application/x-rtp,...` pipelines, with `fakesink` instead of a window) and that TCP 5000 accepts a connection.
5. Check whether our own Argus head streams still work while the service runs (does it use the same sensors?).
6. Add depth to the relay and a depth tile to the camera panel (raw mm values, coloured in the browser, so the distance under the cursor can be shown).
