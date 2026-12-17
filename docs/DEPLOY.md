# Running the live server at boot (Jetson Thor)

`bridge/deploy/h2-doctor.service` runs `h2-doctor server live` from boot, always on, and
restarts it if it exits with an error. It never moves the robot: it subscribes to DDS, asks
query-only getters, and takes the dashboard's harmless commands (speaker volume, light strip).

## The service's own checkout

The service doesn't run from the dev checkout (`~/dev/h2_diagnostic_doctor` on the Thor). It runs from a
**git worktree** pinned to one commit of `main`: `~/dev/h2-doctor-service`. Before this, the service ran
whatever branch the dev checkout was on, and on 2026-12-02 an old branch made it restart in a loop
(`invalid choice: 'server'`). Now switching branches in the dev checkout doesn't touch the service.

- **Worktree:** a second folder with its own checkout of the same repo. It shares the history, so
  `git fetch` in either folder updates both.
- **Detached:** the worktree is on a commit, not a branch (`--detach`). It only moves when you move it,
  and git allows it even while `main` is checked out in the dev folder.
- **Where:** next to the dev checkout, never elsewhere. `bridge/pyproject.toml` finds the SDK at
  `../../unitree_sdk2_python` (from `bridge/`), so the worktree must share the dev checkout's parent
  folder (`~/dev/`).
- **Its own venv:** `~/dev/h2-doctor-service/bridge/.venv`, separate from the dev one. Run scripts that
  command the robot (`motion_tests/`, `features/`) from the dev checkout, never from the service's.

Create it once, from the dev checkout:

```bash
cd ~/dev/h2_diagnostic_doctor
git fetch
git worktree add --detach ../h2-doctor-service origin/main
cd ../h2-doctor-service/bridge && uv sync
.venv/bin/h2-doctor server --help      # check it runs
```

## Install

On the Thor, from the **service's worktree** root (`~/dev/h2-doctor-service`), with its venv set up:

```bash
cd ~/dev/h2-doctor-service
BRIDGE="$(pwd)/bridge"
CYCLONEDDS_HOME="/path/to/cyclonedds/install"     # the value in your main checkout's bridge/.envrc
ls "$CYCLONEDDS_HOME/lib/libddsc.so"               # must exist: a blank or wrong path breaks the service

sed -e "s|@USER@|$USER|g" \
    -e "s|@BRIDGE@|$BRIDGE|g" \
    -e "s|@CYCLONEDDS_HOME@|$CYCLONEDDS_HOME|g" \
    bridge/deploy/h2-doctor.service | sudo tee /etc/systemd/system/h2-doctor.service > /dev/null

sudo systemctl daemon-reload
sudo systemctl enable --now h2-doctor    # start now and at every boot
```

After changing the template, run the same commands again (the installed copy doesn't follow the repo).
`bridge/.envrc` is local (not in git), so the worktree has none: type the path, don't read it from
there (2026-12-14: reading it gave a blank path and the service failed with `lib/libddsc.so`).
Check with `systemctl is-enabled h2-doctor` (should say `enabled`): on 2026-12-03 it was found
`disabled`, so it wouldn't have started at the next boot.

## Update (after merging into `main`)

Pushing to `main` changes nothing on the Thor until you move the worktree:

```bash
cd ~/dev/h2-doctor-service
git fetch
git checkout --detach origin/main
git log --oneline -1                 # the commit the service will run
cd bridge && uv sync                 # only does work if the dependencies changed
sudo systemctl restart h2-doctor
sleep 5 && sudo journalctl -u h2-doctor --since "10 seconds ago" --no-pager   # expect "Serving the 6 core topics"
```

`systemctl status` right after `restart` is too early: it shows `active (running)` before the
server has said "Serving the 6 core topics" (about 2 s). The journal is read by time, not by
line count, because in development mode the FSM poller adds a `send request error` line every
second.

If the commit changed `bridge/deploy/h2-doctor.service`, run the Install commands again instead of
only `restart`. To go back, `git checkout --detach <older commit>`, `uv sync`, restart.

## Milestones (tags)

A **tag** is a permanent name for one commit (a branch moves on with every commit; a tag never
moves). Each milestone is an annotated tag `v0.x.0` on `main`, with a one-line message saying what it
brought. `0` means early and still changing; `x` counts the milestones.

**When to tag:** a set of work has landed on `main` **and has run on the robot**, so a tag always
means "this worked here". Tag the commit, not a branch, and push it (tags don't go with branches):

```bash
git tag -a v0.8.0 <commit> -m "What this milestone brought"
git push origin v0.8.0
git tag -n                           # every tag with its message
```

| Tag | Date | Milestone |
|---|---|---|
| `v0.1.0` | 2026-11-24 | CLI + DDS discovery |
| `v0.2.0` | 2026-11-26 | Telemetry (watch, record, replay) + checkup |
| `v0.3.0` | 2026-11-27 | WebSocket server for the dashboard |
| `v0.4.0` | 2026-12-04 | FSM state in the dashboard, CPU cut, home screen, boot service |
| `v0.5.0` | 2026-12-10 | Dashboard tabs, commands, camera window, voice + vision |
| `v0.6.0` | 2026-12-11 | Bridge refactor, data catalog, Dex5 hands |
| `v0.7.0` | 2026-12-14 | SDK leak fix, no command key |

**Using them:**

```bash
git switch --detach v0.5.0           # look at a milestone (git switch main to come back)
git switch -c fix/something v0.5.0   # start work from one
git log --oneline v0.6.0..v0.7.0     # what changed between two
```

**On the Thor**, the service can run a milestone instead of the newest `main`: in the Update steps
above, `git fetch --tags` and `git checkout --detach v0.7.0` instead of `origin/main`. `git describe
--tags` in `~/dev/h2-doctor-service` then says which one it runs (e.g. `v0.7.0`, or
`v0.7.0-3-g1a2b3c4`: 3 commits after it).

## Use

```bash
systemctl status h2-doctor          # running? last lines of output
sudo journalctl -u h2-doctor -f     # follow its output (sudo: without it you may see only systemd's lines)
sudo systemctl restart h2-doctor    # e.g. after an update (see Update)
sudo systemctl disable --now h2-doctor   # stop it and don't start at boot
```

To check the service ignores the dev checkout: switch the dev checkout to another branch,
`sudo systemctl restart h2-doctor`; it must stay `active (running)` (passed 2026-12-03).

## Remove the worktree

Stop or reinstall the service elsewhere first, then let git do it (a plain `rm -rf` leaves git's
record of the worktree behind):

```bash
cd ~/dev/h2_diagnostic_doctor
git worktree remove ../h2-doctor-service     # refuses if it has local changes; --force to override
git worktree list                            # check
```

The dashboard connects to `ws://<thor address>:8765`.

## Cameras at boot

Three pieces in `bridge/deploy/`, so the head cameras and the camera relay come up by themselves after a
reboot instead of by hand (terminal A and B in `docs/CAMERAS.md`):

| Piece | What it does | Runs as |
|---|---|---|
| `camera-bringup.sh` + `h2-camera-bringup.service` | Unitree's two bring-up scripts (`set_i2c3.sh`, `load_modules.sh`), once at boot; skipped if the camera driver (`sgcam_gmsl2`) is already loaded | root (the scripts load kernel modules) |
| `nvargus-daemon-h2.conf` | a **drop-in** for NVIDIA's own `nvargus-daemon` service: adds to it without replacing it. Starts it after the bring-up, with the vendor's `enableCamInfiniteTimeout=1` and `NVCAMERA_NITO_PATH=CONFIG` (a keyword, not a folder: without it the daemon finds no head cameras) | (NVIDIA's service) |
| `h2-camera-relay.service` | `camera_relay/relay.py` on port 8090, always on, restarted if it crashes | your user (its SSH key reaches PC2) |

**Installed on the robot 2026-12-14.** What that changed on the Thor, all of it undone by "Undo" below:

| File on the Thor | From | Owner |
|---|---|---|
| `/usr/local/sbin/h2-camera-bringup` | a copy of `bridge/deploy/camera-bringup.sh` | root, 0755 |
| `/etc/systemd/system/h2-camera-bringup.service` | `bridge/deploy/h2-camera-bringup.service`, `@UNITREE_DIR@` filled in | root |
| `/etc/systemd/system/nvargus-daemon.service.d/h2-cameras.conf` | `bridge/deploy/nvargus-daemon-h2.conf` | root |
| `/etc/systemd/system/h2-camera-relay.service` | `bridge/deploy/h2-camera-relay.service`, `@USER@`/`@BRIDGE@` filled in | root |

Plus two services enabled at boot: `h2-camera-bringup` and `h2-camera-relay`. Nothing else changes:
Unitree's scripts and the daemon's service file stay as they are, and nothing here talks to the motors.
(On the H2 that service file is already a local copy, `/etc/systemd/system/nvargus-daemon.service`, with
`enableCamInfiniteTimeout=1` added by Unitree, and it was already enabled at boot before we came, so the
`enable` below changes nothing for it.)

**What runs, and when.** The bring-up runs once at boot and exits. The daemon and the relay keep
running, but the relay opens a camera only while someone watches it (a dashboard tile on screen, head
tracking), shares one capture between viewers, and stops it 3 s after the last one leaves
(`LINGER_S` in `relay.py`). A `POST /check` opens every camera briefly to measure it; `GET /health`
only reads the last numbers. So with no camera on screen, no camera runs.

`h2-doctor.service` runs `server live --relay` (since 2026-12-14): the bridge asks the relay how the
cameras are (`POST /check` once, then `GET /health` every 5 s), for checkup's `cameras` rule and the
dashboard's Camera health pane. Without the camera services installed, that rule just warns
"camera relay" and everything else works; to drop it, remove `--relay` from the installed unit's
`ExecStart` and restart.

### Before installing: check two things by hand (once)

```bash
cat ~/.Unitree/set_i2c3.sh ~/.Unitree/YUSHU_4A_AGTH_G2Y_7.1/load_modules.sh   # what root will run at boot
lsmod | grep -i -E "sgcam|max9"        # after a manual bring-up: the driver's name must be sgcam_gmsl2
```

If `lsmod` shows another name, change `MODULE=` in `camera-bringup.sh` before installing. The scripts
must not ask anything (no prompts): at boot nobody is there to answer.

### Install

On the Thor, from the service's worktree (`~/dev/h2-doctor-service`, see above; update it first so it has
these files):

```bash
cd ~/dev/h2-doctor-service
BRIDGE="$(pwd)/bridge"
UNITREE_DIR="$HOME/.Unitree"

# 1. bring-up: a root-owned copy of the script, and its service
sudo install -o root -g root -m 0755 bridge/deploy/camera-bringup.sh /usr/local/sbin/h2-camera-bringup
sed -e "s|@UNITREE_DIR@|$UNITREE_DIR|g" bridge/deploy/h2-camera-bringup.service \
    | sudo tee /etc/systemd/system/h2-camera-bringup.service > /dev/null

# 2. the camera daemon's drop-in
sudo mkdir -p /etc/systemd/system/nvargus-daemon.service.d
sudo cp bridge/deploy/nvargus-daemon-h2.conf /etc/systemd/system/nvargus-daemon.service.d/h2-cameras.conf

# 3. the relay
sed -e "s|@USER@|$USER|g" -e "s|@BRIDGE@|$BRIDGE|g" bridge/deploy/h2-camera-relay.service \
    | sudo tee /etc/systemd/system/h2-camera-relay.service > /dev/null

sudo systemctl daemon-reload
sudo systemctl enable h2-camera-bringup h2-camera-relay nvargus-daemon
sudo systemctl start h2-camera-bringup && sudo systemctl restart nvargus-daemon && sudo systemctl start h2-camera-relay
```

### Check

```bash
systemctl is-enabled h2-camera-bringup nvargus-daemon h2-camera-relay   # enabled x3
systemctl show nvargus-daemon -p Environment                           # enableCamInfiniteTimeout=1 and NVCAMERA_NITO_PATH=CONFIG
sudo journalctl -u h2-camera-bringup --no-pager                        # "loaded" or "already loaded"
curl -s -X POST localhost:8090/check | python3 -m json.tool            # four cameras, "ok": true
```

Then **reboot once** and run the same checks without doing anything by hand: that's the real test.

### Update and undo

- After a commit changed `bridge/deploy/`: run the Install commands again (the installed copies don't
  follow the repo). After a commit changed only `camera_relay/relay.py`: move the worktree (Update,
  above), then `sudo systemctl restart h2-camera-relay`.
- Logs: `sudo journalctl -u h2-camera-relay -f` (each camera start/stop, each viewer, each check).

### Undo

Back to before (cameras brought up by hand after each reboot, `docs/CAMERAS.md`):

```bash
# stop our two services and take them off the boot list
sudo systemctl disable --now h2-camera-relay h2-camera-bringup
# delete the four installed files
sudo rm /etc/systemd/system/h2-camera-relay.service /etc/systemd/system/h2-camera-bringup.service
sudo rm /usr/local/sbin/h2-camera-bringup
sudo rm /etc/systemd/system/nvargus-daemon.service.d/h2-cameras.conf
# systemd forgets them; the daemon restarts as it was before (we never edit its own file)
sudo systemctl daemon-reload
sudo systemctl restart nvargus-daemon
```

The camera drivers stay loaded until the next reboot (unloading them isn't needed; a reboot without the bring-up leaves them out).
Check: `systemctl list-unit-files 'h2-camera*'` lists nothing, `systemctl show nvargus-daemon -p
DropInPaths` is empty, and its `Environment` no longer has `NVCAMERA_NITO_PATH` (the head cameras then
need the manual daemon from `docs/CAMERAS.md` again).

## Good to know

- **Boot order.** If `eth10` isn't up yet, DDS can't start, the command exits 1 and systemd retries
  every 5 s. If the robot's boards aren't publishing yet, the server still runs and its snapshots show
  the topics as silent until data arrives.
- **Who can connect.** It listens on every interface (`0.0.0.0`) with no login. To limit it to one
  network, add `--host <that interface's address>` to `ExecStart` (before `live`: it's a `server` option).
- **Other commands still work alongside it** (`telemetry watch`, `checkup`): DDS allows many
  subscribers. Only a second server on port 8765 would clash.
- **Cost when no browser is connected:** the poll loop and checkup keep running at 30 Hz (the JSON is
  skipped). Measured 2026-12-03 (merged `main`, FSM poller on): **~24 % of one core idle, ~34 % with a
  dashboard connected** (the JSON at 30 Hz is ~10 points). Close every dashboard tab before measuring
  idle. To measure, 60 s of CPU time:
  `a=$(systemctl show h2-doctor -p CPUUsageNSec --value); sleep 60; b=$(systemctl show h2-doctor -p CPUUsageNSec --value); echo "scale=1; ($b - $a) / 600000000" | bc`.
  If it matters, see the socket-activation idea (start on first connection, exit when idle), not built.
