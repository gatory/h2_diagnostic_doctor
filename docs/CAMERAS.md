# Cameras

Where the H2's cameras are and how to look at them by hand. Found on 2026-11-30 by testing on the robot; nothing in `h2_bridge` reads cameras yet. Reading a camera changes nothing on the robot, but a camera device can usually be used by only one program at a time: check that no Unitree process is using it first (`ps aux | grep -iE "camera|video|gst|ffmpeg"`).

## Summary

| Camera | Computer | Device | Formats | How to read it |
|---|---|---|---|---|
| Head, stereo (SENSING Astra S56C, RAW, [calibration below](#calibration-read-from-the-camera-2026-12-17)) | Jetson Thor | Argus sensors 0 and 1 (`/dev/video0`, `/dev/video1`) | one mode: 2560 x 1984 @ 30 fps | `nvarguscamerasrc sensor-id=0/1` (needs `nvargus-daemon`) |
| Wrist cameras (two, "Abham Image", USB `1c45:6200`) | PC2 (`unitree-H2-pc2`, 192.168.123.162) | `/dev/video0` and `/dev/video2` (`video1`/`video3` are their metadata nodes) | MJPEG up to 2688 x 1520; YUYV up to 1920 x 1080 | `ffplay` / `v4l2src` like a webcam |
| Thor ports cam_2, cam_3 | Jetson Thor | `/dev/video2`, `/dev/video3` | driver set up for SHF3L (YUV) | nothing connected ("Signal lost") |

**Left and right (tested 2026-12-10, hand in front of one camera):** head sensor 0 = the robot's **left** eye, sensor 1 = right; PC2 `/dev/video0` = **left** wrist, `/dev/video2` = right. So the relay's `/head/0` and `/wrist/0` are the left ones.

## Head stereo camera (Thor)

- **Hardware:** a GMSL2 adapter board with 4 camera ports. Driver package and its readme: `~/.Unitree/YUSHU_4A_AGTH_G2Y_7.1/` on the Thor, copy in [vendor/CAMERA_DRIVER_README.md](vendor/CAMERA_DRIVER_README.md). Driver version (`v4l2-ctl -d /dev/video0 -C version`): `linux-38.4-jetpack-7.1_S56C_SHF3L_Date20260519_V1.1`, so S56 stereo on cam_0 + cam_1 and SHF3L YUV cameras on cam_2/cam_3.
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

### Seen by `h2-doctor discovery --cameras` (2026-12-11)

- **Relay** (`relay.py --check` running): head/0 and head/1 640x496 at ~34 fps, wrist/0 and wrist/1 640x480 at 14.5 fps, all ok. (34 was a measuring error: a camera sends extra pictures in a burst when it starts. Measured again on 2026-12-16 with the cameras already running: 30.0 and 15.0. The check now waits `SETTLE_S`, 1 s, before counting.)
- **Thor's video devices** appear only after the bring-up (none at all before it). One capture driver (`tegra-camrtc-capture-vi`) numbers the cameras and their parts (`v4l-subdev*`: CSI, sensor) together, so `/sys/class/video4linux/videoN/index` is 0, 6, 8 and 10 for video0 to video3. Index > 0 means "metadata node" only for USB cameras (`uvcvideo`), and the probe skips it only there.

### Calibration (read from the camera, 2026-12-17)

SENSING calibrates each camera at the factory and stores the result on a small memory chip (EEPROM) inside it. We read ours on 2026-12-17. Depth, SLAM and anything else that measures from the pictures needs these numbers.

**Terms**

- **Intrinsics:** one lens's numbers: focal length `fx`, `fy` and picture centre `cx`, `cy`, in pixels of the full 2560 x 1984 picture.
- **kb4:** the fisheye lens model (Kannala-Brandt, 4 numbers `k1..k4`: r(θ) = θ + k1·θ³ + k2·θ⁵ + k3·θ⁷ + k4·θ⁹). It's OpenCV's `cv2.fisheye` model, and the one cuVSLAM calls `Fisheye`.
- **Extrinsics:** how the right eye sits relative to the left: a rotation `R` and an offset `T`, in millimetres.

**The camera**

| | |
|---|---|
| Model | SENSING Astra S56C (lens 2.67 mm, F2.0, both stored on the chip; the older S56 has a 2.18 mm lens) |
| Serial number | `I06232288` (stored on the chip; SENSING's resources page finds files by serial number) |
| Sensors | 2 x VB1940, global shutter, 2560 x 1984 @ 30 fps (from SENSING's sDepth SDK readme) |
| Distance between the eyes | 60.0 ± 0.5 mm in the spec; 60.0 mm between the lens centres in SENSING's 3D model |
| Datasheet and 3D model | `temp/Astra S56x_Vx.zip`, `temp/S56C.zip` (not in git) |

**The values**

| | Left eye (sensor 0, `/head/0`) | Right eye (sensor 1, `/head/1`) |
|---|---|---|
| fx, fy | 1186.758353, 1186.636404 | 1185.872347, 1185.730215 |
| cx, cy | 1243.490212, 957.9500129 | 1269.612672, 952.8039875 |
| k1..k4 | -0.0708877624, -0.0104564867, 0.0095835798, -0.0037813426 | -0.070849296, -0.0097848991, 0.0080851688, -0.0027552656 |

Ready to paste into Python and OpenCV:

```python
import numpy as np

SIZE = (2560, 1984)  # width, height; scale fx, fy, cx, cy by the same factor for a smaller picture
K_LEFT = np.array([[1186.758353, 0, 1243.490212], [0, 1186.636404, 957.9500129], [0, 0, 1]])
K_RIGHT = np.array([[1185.872347, 0, 1269.612672], [0, 1185.730215, 952.8039875], [0, 0, 1]])
D_LEFT = np.array([-0.0708877624, -0.0104564867, 0.0095835798, -0.0037813426])
D_RIGHT = np.array([-0.070849296, -0.0097848991, 0.0080851688, -0.0027552656])
# right eye relative to left, OpenCV's convention: X_right = R @ X_left + T (millimetres)
R = np.array([[0.9999840064, -0.0003137094, 0.0056469877],
              [0.0003328127, 0.9999942246, -0.0033822953],
              [-0.005645894, 0.0033841205, 0.9999783356]])
T = np.array([-59.78056947, -0.8100003626, 0.3999957379])
```

So the eyes are **59.79 mm apart** and turned **0.38°** from each other.

**How we know they're right**

- **View angle:** the values give 139.9° x 101.9° for the left eye and 139.5° x 101.9° for the right. The spec says 140° x 102°.
- **The pictures line up.** `temp/cam0.jpg` and `cam1.jpg` (2026-11-30, the two eyes taken one after the other, not at once) were straightened with `cv2.fisheye.stereoRectify` at half size, and 622 points found in both were compared:

| Values used | Height gap between the eyes (median) | Points within 1 px |
|---|---|---|
| These values | 0.38 px | 81% |
| `R` and `T` inverted | 2.6 px | 13% |
| No calibration, eyes 60 mm apart and parallel | 1.2 px | 37% |

So the left/right order and the direction of `R`, `T` are right as written.

**Still to check**

- **Field names:** worked out from the values, not from SENSING's layout document, *Depth Camera OTP Data Format Definition_pub* (Feishu, link on SENSING's [intrinsic parameters page](https://wiki.sensing-world.com/docs/1_1_Serdes_Camera/GMSL_Camera/Getting_Started/Camera_Intrinsic_Parameters); password `SensingOTP2024`, given on that page). The document would also say whether the chip holds more, such as the position of the camera's IMU.
- **Distances:** lining up proves the eyes are aligned, not that distances are right. A wrong focal length or eye distance would scale every depth by the same factor. Test against a tape measure at 1, 2 and 3 m before building on depth.
- **Since the factory:** mounting the camera in the head or a knock could have moved it a little. The 0.38 px above suggests not much.

**How it was read (once; you don't need to do it again)**

- The chip answers at **I2C bus 3 (`i2c-3`, the cameras' bus), address `0x50`**. The device tree asks for it to be moved to `0x30`-`0x33` (`eeprom-addr`), but nothing answers there; the driver (`sgcam-gmsl2.ko`) knows the chip but doesn't publish its contents (`v4l2-ctl -l` has no EEPROM control).
- Camera relay stopped first (`sudo systemctl stop h2-camera-relay`, started again after). Read with **plain reads only**, which write nothing:

```bash
for i in $(seq 64); do sudo i2ctransfer -y 3 r32@0x50 || break; done > ~/eeprom_0x50.txt
```

  The file is still on the Thor at `~/eeprom_0x50.txt`. Reads continue from wherever the chip last stopped, so we know the values' order but not their exact addresses.
- Numbers are 8-byte doubles, little-endian, each followed by 4 bytes of checksum. The serial number and the lens's 2.67 mm / F2.0 (4-byte floats) are next to them.

> [!WARNING]
> Don't use SENSING's commands that start with `w2@...` (set an address, then read) on this bus until the layout document confirms the chip takes 2-byte addresses. On a chip that takes 1-byte addresses, the second byte is **written** into the chip. Never add `-f` (it forces past a driver).

### Driver, sync and I2C bus (measured 2026-12-17)

All of these only read; none changes the camera.

- **Driver log at boot** (`sudo dmesg | grep -i sgcam`): `Der-0 port 0 camera sgcam-gmsl2-0 (s56) been detected!`; ports 2 and 3 give `sensor_probe ... detect error` (nothing plugged in, as "Signal lost" said). Driver `sgcam-gmsl2` v2.0.6, module `~/.Unitree/YUSHU_4A_AGTH_G2Y_7.1/ko/sgcam-gmsl2.ko`.
- **Driver controls** (`v4l2-ctl -d /dev/video0 -l`): one sensor mode; `gain` 100-401, `exposure` 40-30001 µs (auto exposure moves them; 157 and 29999 when read); `frame_rate` fixed at 30; `version` as above. No control holds the calibration (NVIDIA's camera framework has an "EEPROM data" control, but this driver doesn't register it).
- **Stereo trigger sync looks on:** `trig_mode` = 1 (slave) and `trig_pin` = 131079 = `0x20007` on `/dev/video0`. That's exactly the S56 setting in the vendor readme (section 7), so both eyes should start each picture on the same hardware signal. **Not measured yet:** the time gap between the two eyes' pictures (SENSING measured 0.008-0.019 ms on their own S56C setup; cuVSLAM needs under 0.1 ms).
- **I2C bus 3 (`i2c-3`) is the cameras' bus:** `i2cdetect -l` shows it as adapter `c610000`, the one the device tree puts the cameras on. On it: the Thor-side receiver chip MAX96712 (`0x29`), the four camera ports' entries (`0x20`-`0x23`, port N at `0x20+N`) and the head camera's calibration chip (`0x50`, see above). With the camera idle, `0x30`, `0x31` and `0x51` don't answer (`Remote I/O error`).
- **`argus_syncstereo`** is installed in `/usr/local/bin` (with `argus_syncStereoRawReprocess`): NVIDIA's sample that captures two cameras together. **It doesn't work with our setup** (tried 2026-12-17, relay stopped): Argus lists sensors 0 to 3, then `Total Module Count is 0` and it captures from 0 sensors. The sample only uses sensors the device tree groups into a stereo module, and ours doesn't (the sensors' placements also read oddly: 0 "rear", 1 "front"). So it says nothing about sync either way.
- **Raw capture straight from the driver** (2026-12-17, relay stopped, `bypass_mode=0`, set back to 1 afterwards): `/dev/video0` (left) gives raw `GB10` (10-bit Bayer) pictures at 2560 x 1984, 33.330 ms apart, with the driver's timestamps (`ts-monotonic, ts-src-eof`). `/dev/video1` (right) gives **nothing**, alone or together with the left: `tegra-camrtc-capture-vi ... uncorr_err: request timed out after 2500 ms`, although the driver switches its stream on (`max96712 ... 0x0516 = 0x01`). Through Argus the right eye works, so Argus does something for it that this path doesn't. Not pursued: the next step would be changing driver or deserializer settings. Measure sync through Argus instead.
- **Colour tuning file:** `/var/nvidia/nvcam/settings/camera_overrides-linux-38.4-jetpack-7.1_S56C_Date20260506_V1.0.isp` (copy in `~/.Unitree/`), Unitree's S56C image tuning. It's about colour and exposure, not lens shape.

### Other camera software on the Thor (checked 2026-12-17)

So nobody goes looking for these cameras again:

- **No calibration file on disk.** Searched by name (`*calib*`, `*intrinsic*`, `*extrinsic*`, `*s56*`, `*stereo*`) and by content in `~/.Unitree`: only other cameras' examples. The calibration lives on the camera's chip (above).
- **Intel RealSense software** (librealsense, built in `~/.Unitree/librealsense`, installed as root; the files carry the date 2026-05-06, the same as the S56C tuning file). `~/Documents/librealsense2/presets/sample.preset` names a D435I, but it's Intel's example file copied by the installer (the same file is in `librealsense/tools/realsense-viewer/presets/`). **No RealSense found on the robot**; not proven for the Thor's USB ports (`rs-enumerate-devices -s` not run yet).
- **Stereolabs ZED SDK** in `/usr/local/zed`. No ZED camera found.
- The head camera is neither: it's a GMSL2 camera read through Argus, and the driver names it `S56C`.

### The eyes are hardware-synced (measured 2026-12-21)

`bridge/features/stereo_depth/sync_capture/stereo_times.cpp` (built on the Thor with CMake, relay stopped) opens
Argus sensors 0 and 1 in **one capture session** and reads each picture's own timestamps. 10 s, 297 pairs at 29.7/s,
no picture dropped or unpaired, full 2560 x 1984:

- **Gap between the eyes' start of frame: median 6 µs, 95 % 6 µs, largest 15 µs** (values 5, 6, 14, 15 µs; the
  clock counts whole µs). SENSING measured 8-19 µs on their own S56C. cuVSLAM needs under 100 µs.
- **How to read it:** in a two-sensor session both pictures of a pair carry the **same** metadata record (every
  value identical, so comparing left with right "sensor timestamps" gives exactly 0). The record holds both sensors'
  start of frame: `getSensorSofTimestampTsc()` = the first sensor (left), `getSensorSofTimestampTsc2()` = the second
  (right). NVIDIA's `syncStereo` compares the same two.
- `argus_syncstereo` itself can't be used: it looks for a "stereo module" in the device tree and finds none
  ("Total Module Count is 0", 2026-12-17). `argus_syncsensor` printed nothing (it doesn't read timestamps).

### Still to measure, before depth and SLAM

Each one needs the one before it, apart from 5 and 6.

| # | Measure | How | Good enough when |
|---|---|---|---|
| 1 | ✅ Time gap between the two eyes (**measured 2026-12-21: median 6 µs, largest 15 µs**, below) | `bridge/features/stereo_depth/sync_capture/stereo_times` | under 0.1 ms (cuVSLAM's limit) |
| 2 | Depth against a tape measure | a flat target at 1, 2 and 3 m, depth from the calibration | within the expected error (next table), no steady over- or under-reading |
| 3 | Camera's position on the robot | URDF `camera` link (87 mm forward, 30 mm left, 10 mm up from `head_yaw_link`, no rotation given) + head joint angles; check with an object at a known spot in front of the robot | object lands where it is, within a few cm |
| 4 | Head shell in the pictures | mark the blurred inner bottom corner of each eye once | mask covers it at every head angle |
| 5 | Camera time vs joint time | camera timestamps against `LowState_.tick` | offset known and steady |
| 6 | GPU and CPU left over | `tegrastats` with YOLO, Ollama and socialize running | room for depth (and later SLAM) at 30 fps |

**Expected depth error** (estimate, not measured: half a pixel of matching error on a 960-pixel-wide, 90° view, focal ~480 px; 60 mm between the eyes):

| Distance | 0.5 m | 1 m | 2 m | 3 m | 5 m |
|---|---|---|---|---|---|
| Error | 0.4 cm | 1.7 cm | 7 cm | 16 cm | 43 cm |

The error grows with the square of the distance, so this camera suits people, tables and nearby obstacles, not measuring a room.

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

## Plan: camera check at startup (designed and built 2026-12-10; the relay's check ran on the robot 2026-12-11, all four ok; the camera poller and checkup rule not tried there yet)

**Goal:** a broken, missing or stuck camera shows up in the preflight and the Checkup tab like any other fault, without the bridge ever touching video.

**Terms**
- **Health check:** the relay opens each camera for about 3 s, counts the pictures and looks at them, then closes it again.
- **Pseudo-topic:** a message the bridge makes itself and puts in the same inbox as the robot's messages, like the FSM poller's `h2doctor/fsm`. It is recorded and replayed like the rest, and is not in `CORE_TOPICS` (so the topic-rate rule ignores it).

### 1. Relay: measure (`bridge/camera_relay/relay.py`)

- **`POST /check`:** runs a health check and answers with the result. Each camera that nobody is watching is opened for `SETTLE_S` + `CHECK_S` (3 s after its first picture; at most 8 s to get one). The head eyes run at the same time, and so do the two wrists. A camera someone is watching is not opened again: its numbers come from the live stream.
- **`GET /health`:** answers at once with the last check's result, plus live numbers for cameras being watched. Never opens a camera.
- **Per camera:**

  | Field | Meaning |
  |---|---|
  | `ok` | at least one picture arrived |
  | `fps` | pictures per second over the check |
  | `width`, `height` | read from the JPEG header (no decoding, standard library only) |
  | `frozen` | the last pictures were byte-for-byte identical (a live sensor always has some noise) |
  | `jpeg_kb` | average picture size: recorded to learn what a covered or dark lens looks like; **not judged yet** |
  | `watched` | numbers come from a viewer's stream, not a check |
  | `error` | the capture program's last error line, if it failed |
  | `checked_at` | when these numbers were measured |
- To keep the stream code simple, the relay counts pictures while passing them on: it finds the `--frame` markers it already sends.

### 2. Bridge: ask (`telemetry/sources/pollers/cameras.py`)

- A `CameraPoller` thread, like `FsmPoller`, run by the live source when a relay address is given: `server live --relay` (the relay on the same computer, `http://127.0.0.1:8090`) or `--relay URL`; also `checkup --relay`. `telemetry watch` asks by default (`--no-cameras` turns it off). In the other two it's **off by default** (changed 2026-12-10) until the relay is a boot service: otherwise the dashboard would warn "can't reach the camera relay" whenever it isn't running.
- At start: `POST /check` once (a few seconds). After that: `GET /health` every 5 s (cheap, opens nothing).
- Each answer, or the failure to get one, is one message on the pseudo-topic `h2doctor/cameras` (`CAMERA_TOPIC` in `telemetry/constants.py`): `{"reachable": true, "error": null, "cameras": {"head/0": {...}, ...}}`.
- Plain HTTP to the relay (`urllib`, standard library), small JSON only; video never comes in. If the relay can't be reached, the message says so and the rest of the bridge runs as usual.

### 3. Snapshot: name it (`telemetry/snapshot.py`)

- A `cameras` part: one `CameraHealth` per camera (name, left/right label, the fields above, `age_s` since it was measured) plus `reachable`. None before the first message, and always None from a replay recorded without it.
- Sent to the dashboard as part of the snapshot (`protocol.ts` updated by hand).

### 4. Checkup: judge (`checkup/rules/cameras.py`, limits in `limits.py`)

Rule `cameras`, one subject per camera ("left eye", "right wrist", ...):

| Seen | Status |
|---|---|
| no picture (`ok` false), with the relay's error | fail |
| `frozen` | fail |
| `fps` below half the expected rate (head 30, wrist 15) | warn |
| relay not reachable | warn on subject "camera relay": can't check, not "cameras broken" |
| no camera message for 25 s (the poller stopped) | warn on "camera relay" |

The startup result stays the verdict, with its age in the message ("checked 300 s ago"), until a newer one comes (changed 2026-12-10: dropping it after 60 s would hide a camera that failed at startup).

`hold_s` 0: a check already sums up 2 s. `jpeg_kb` isn't judged until we've measured what a covered lens gives (the same rule as for unknown robot fields). A scenario test in `tests/test_checkup.py`, as for every rule.

### 5. Dashboard

Nothing new is needed: findings already show in the preflight and the Checkup tab. Possibly later: a small camera section in the Telemetry tab, and each camera window tile taking its colour from that camera's finding.

### Things to know

- **Head tracking reads the left eye from the relay** (since 2026-12-10), so it no longer blocks the check or the dashboard. Only a program that opens a camera itself (a hand-made gst-launch stream, for example) still makes the check fail on that camera.
- **Boot order:** the relay needs the camera bring-up (`set_i2c3.sh`, `load_modules.sh`, `nvargus-daemon`) first, so a check right after boot can fail if the bring-up hasn't run. That belongs to step 6 of the dashboard plan (the bring-up and the relay as boot services).
- **Cost:** a check opens all four cameras for about 3 s, once at startup. `GET /health` costs nothing.

### Build order

1. Relay: `/check`, `/health`, frame counting, JPEG header reading; tried with `--fake` (plus a fake camera that freezes or fails). **Done 2026-12-10**, with one change to the plan: the relay now shares one capture per camera between any number of viewers (instead of "newest viewer wins"), so head tracking can read the left eye from it while the dashboard watches too. Head tracking (`detect_person.py`) reads `http://127.0.0.1:8090/head/0` by default now.
2. Bridge: `CameraPoller`, `CAMERA_TOPIC`, `snapshot.cameras`, tests with a fake relay. **Done 2026-12-10** (`tests/test_cameras.py`).
3. Checkup rule, limits, scenario test. **Done 2026-12-10**; also tried against the real relay with `--fake-fault` (frozen right eye and failing right wrist both fail; relay stopped = "connection refused").
4. On the robot: a normal check, then the relay stopped, then one lens covered (to measure `jpeg_kb` for a later rule).

## Plan: cameras in the dashboard (phase 1, decided 2026-11-30, built and working on the robot 2026-12-10)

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
- **Relay:** on the Thor, one HTTP port (8090), paths `/head/0`, `/head/1`, `/wrist/0`, `/wrist/1`. A small standalone Python script (standard library HTTP server, one subprocess per stream), run as its own systemd service. **Lives in `bridge/camera_relay/`** (decided 2026-12-09), standalone and never imported by `h2_bridge`. Prototype written 2026-12-09, tested with `--fake` only (see its README).
- **Dashboard (decided 2026-12-09, built 2026-12-10 in `dashboard/src/ui/cameras/`): a floating camera window** over any tab, not a tab of its own, opened from the camera button in the bottom bar; chips pick the cameras (the pick is remembered, the window always starts closed), drag by the title bar, resize from the corner. The relay is found on the bridge's host, port 8090. It shows either the head eyes or the wrist cameras, with `<img>` tiles pointing at the relay (address from the page URL, like `?bridge=`). Closing the window removes the `<img>`s; the browser closes the connections and the relay stops the captures. Browsers allow about 6 open HTTP connections per host, so 4 streams fit.
- **Toggle from the controller (decided 2026-12-09, built 2026-12-10, switched off):** L1 / R1 = left / right eye, L2 / R2 = left / right wrist, plus the dashboard's button. The snapshot carries the controller (`snapshot.remote`, read-only); `dashboard/src/ui/cameras/controllerTaps.ts` counts only a clean tap (one button, released within 0.5 s, no other button in between), so starting one of Unitree's combos (L2 + B, ...) flips nothing. Live only, never from a replay. **On since 2026-12-10** (`CONTROLLER_TOGGLE`): the H2 manual lists no function for L1, R1, L2 or R2 pressed alone, only in combos. Tried on the robot 2026-12-10: taps toggle the cameras as planned.
- **Camera check at startup (agreed 2026-12-10, not designed in detail yet):** the relay gets a `/health` path (per camera: present, frame rate, size, all-black / frozen picture; cameras being watched are judged from their live stream, not grabbed again); the bridge asks it at startup and every 10-30 s (small JSON, never video) as a pseudo-topic like the FSM poller, and a checkup rule gives the verdict, so it shows in the preflight and the Checkup tab.
- **Model overlay (decided 2026-12-09):** the model (YOLO first) runs in the NVIDIA PyTorch container, reads a stream from the relay, and sends only its results (boxes, labels, frame time); the dashboard draws them over the picture.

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

4. **Relay prototype** on the Thor (written 2026-12-09: `bridge/camera_relay/relay.py`): serves the four paths, starts/stops the subprocesses per viewer. First version: one viewer per camera (sharing one capture between several viewers comes later). Test by opening `http://172.16.68.113:8090/head/0` straight in Chromium.
5. **Dashboard camera panel** with the four tiles.
**Robot test of steps 1-4 (2026-12-10):** SSH Thor -> PC2 by key works; all four cameras show through the relay, on its test page and in the dashboard's camera window; no delay you can see. PC2's ffmpeg (one per wrist) used about 0 % CPU in a `top` snapshot (copying JPEGs, no decoding). Thor CPU not measured yet.

6. **Boot:** the camera bring-up (`set_i2c3.sh`, `load_modules.sh`) and the relay as systemd services. **Written 2026-12-10, installed on the robot 2026-12-14:** `bridge/deploy/` (`h2-camera-bringup.service` + `camera-bringup.sh`, a drop-in that gives NVIDIA's `nvargus-daemon` service the readme's `enableCamInfiniteTimeout=1` and `NVCAMERA_NITO_PATH=CONFIG` (needed: without it "No cameras available", 2026-12-14) and orders it after the bring-up, `h2-camera-relay.service`); install steps in `docs/DEPLOY.md`, "Cameras at boot". Whether the plain daemon would do without the setting stays untested: the drop-in sidesteps the question.

**Measure along the way:** Thor CPU of the relay and pipelines (step 4, `top`), PC2 CPU of ffmpeg (step 2), and the delay as seen in the dashboard.

## Unitree stereo/depth service (not on this robot yet, checked 2026-12-09)

> [!NOTE]
> **This service may not be meant for our robot** (found 2026-12-17). Unitree's spec table lists two head cameras: the H2's (on PC1, MIPI, 2064 x 1552, 156°) and the H2 PLUS's (GMSL2, 2560 x 1984, 140°). Ours is the H2 PLUS one, on the Thor, while the service runs on PC1. Ask Unitree before waiting on it.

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
