# Running the live server at boot (Jetson Thor)

`bridge/deploy/h2-doctor.service` runs `h2-doctor server live` from boot, always on, and
restarts it if it exits with an error. It is read-only: it only subscribes to DDS.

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
CYCLONEDDS_HOME="/path/to/cyclonedds/install"     # the value in bridge/.envrc

sed -e "s|@USER@|$USER|g" \
    -e "s|@BRIDGE@|$BRIDGE|g" \
    -e "s|@CYCLONEDDS_HOME@|$CYCLONEDDS_HOME|g" \
    bridge/deploy/h2-doctor.service | sudo tee /etc/systemd/system/h2-doctor.service > /dev/null

sudo systemctl daemon-reload
sudo systemctl enable --now h2-doctor    # start now and at every boot
```

After changing the template, run the same commands again (the installed copy doesn't follow the repo).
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
