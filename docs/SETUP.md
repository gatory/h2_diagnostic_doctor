# Setup

Install the project and see it work. Start without the robot, even if you have one: it's the quickest way to know that
everything is installed correctly.

- [Without the robot](#without-the-robot)
- [With the robot](#with-the-robot)
- [If something goes wrong](#if-something-goes-wrong)

## Without the robot

You'll play a recording of the real robot and watch it in the dashboard.

You need Linux, `git`, `cmake`, a C compiler, [uv](https://docs.astral.sh/uv/) and Node.js. These steps were tested in a
fresh clone on Fedora with Node 26 (2026-12-17).

### 1. Get the code

```bash
mkdir Perseus && cd Perseus
git clone https://github.com/gatory/h2_diagnostic_doctor.git
git clone https://github.com/unitreerobotics/unitree_sdk2_python.git
git clone https://github.com/eclipse-cyclonedds/cyclonedds -b releases/0.10.x
```

The three folders must sit next to each other, because the bridge looks for Unitree's SDK there.

### 2. Build CycloneDDS

This library talks to the robot's network. The bridge needs it even without a robot.

```bash
cd cyclonedds
cmake -B build -DCMAKE_INSTALL_PREFIX=install -DCMAKE_INSTALL_LIBDIR=lib
cmake --build build --target install
```

Keep the `LIBDIR` option. Without it, the bridge can't find the library on some systems
([why](JOURNAL.md#a-fresh-setup-couldnt-find-cyclonedds)).

### 3. Install the bridge

```bash
cd ../h2_diagnostic_doctor/bridge
export CYCLONEDDS_HOME="$(realpath ../../cyclonedds/install)"   # needed while installing
uv sync
uv run pytest
```

**You should see** all the tests pass, after about 30 seconds.

### 4. Start the dashboard

```bash
cd ../dashboard
npm ci
npm run dev
```

Open <http://localhost:5173/?bridge=ws://localhost:8765>.

**You should see** a grey robot and "Bridge offline". That's right: nothing is sending data yet. Leave this terminal
running.

### 5. Play the sample recording

In a second terminal, from `h2_diagnostic_doctor/bridge/`:

```bash
uv run h2-doctor server replay ../docs/samples/h2_standing.jsonl.gz
```

**You should see** the robot standing, "Preflight" for 10 seconds, then "1 warning". The warning is real: the battery was
at 18% that day.

After 30 seconds the recording ends, and the page says "Bridge offline" again. Run the command again to replay it.

**It works? Next:** [learn to use the dashboard](../dashboard/README.md#using-it), with this same recording.

## With the robot

> [!IMPORTANT]
> Read [Safety](../README.md#safety) first. Nothing on this page moves the robot, but other scripts in this repository do.

The bridge runs on the robot's computer, the Jetson Thor. The dashboard runs on yours. Both must be on the same network.

### 1. Check that the bridge is running

On our robot, the bridge starts by itself when the robot is switched on. Log in to the Thor and check:

```bash
ssh <user>@<thor-ip>
systemctl status h2-doctor      # q to leave
```

**You should see** `active (running)`. Ask the lab for the user name and password. The address is in the dashboard:
Settings, then Bridge.

**Not running?** Start it by hand, and leave the terminal open:

```bash
cd ~/dev/h2_diagnostic_doctor/bridge
uv run h2-doctor server live
```

Don't do this while the service is running: only one of them can use port 8765.

### 2. Connect the dashboard

On your computer:

```bash
cd h2_diagnostic_doctor/dashboard
npm run dev
```

Open <http://localhost:5173>, without the `?bridge=` part. The dashboard looks for the robot by default. If it stays
offline, open **Settings**, set Bridge to **Robot**, and check the address.

**You should see** the 3D robot in the same pose as the real one. Have someone who knows the robot move it, and the model
moves too.

### 3. Run a health check

On the Thor, from `~/dev/h2_diagnostic_doctor/bridge`:

```bash
uv run h2-doctor checkup
```

It listens for 10 seconds and prints a report.

**Setting up a new Thor?** Do steps 1 to 3 of [Without the robot](#without-the-robot) on it, then follow
[DEPLOY.md](DEPLOY.md) to start the bridge at boot.

## If something goes wrong

| You see | Try |
|---|---|
| "Bridge offline" while a replay is running | The address must end in `?bridge=ws://localhost:8765`, or Settings must say **This computer** |
| "Bridge offline" after it worked | The recording is over: it lasts 30 seconds. Run the command again |
| "Bridge offline" with the robot | Is your computer on the same network? Is the address in Settings right? Is the service running? |
| "Connected · waiting for robot data" | The bridge runs, but hears nothing from the robot. Is the robot on? Is the bridge on the Thor? |
| "Can't serve on ...:8765" | Another bridge is already running there. Stop it, or use the one that's running |
| "Failed to load CycloneDDS library" | Build it again with the `LIBDIR` option (step 2), then `uv cache clean cyclonedds`, `rm -rf .venv` and `uv sync` |
| `uv sync` can't find `unitree_sdk2_python` | The three folders aren't next to each other (step 1) |
| The gear row at the top left is red | Normal in a replay without mode data, and in development mode. Hover over it to see why |

Still stuck? The [journal](JOURNAL.md) has the problems that cost us the most time. If yours isn't there and you solve it,
add it.
