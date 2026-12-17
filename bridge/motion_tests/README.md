# Scripts that move the robot

> [!WARNING]
> Read [Safety](../../README.md#safety) first. Hang the robot from the gantry with its feet clear, and have someone at
> the e-stop. Never run these alone.

Run them from `bridge/`. Both have a `--dry-run` that needs no robot: try that first.

Not part of `h2-doctor`, which only listens, asks query-only getters, and (from `server live`) sets the speaker volume and light strip. These standalone scripts **send commands that move the robot**:

```bash
uv run python motion_tests/head_lowcmd.py --dry-run   # print the planned head targets, no robot
uv run python motion_tests/head_lowcmd.py eth10       # on the Jetson; robot on the gantry
```

`head_lowcmd.py` moves only the head (yaw ±10°, pitch ±5°, slowly) through `rt/lowcmd`. That **releases Unitree's motion control**, so nothing balances the robot: gantry only, someone at the e-stop. Every other motor is held in damping. **Ctrl-C stops it at once** (head soft, all damping), and it stops itself if `rt/lowstate` goes quiet, a head motor reports an error, or the head leaves its clamped range. At the end it asks before handing control back to Unitree's mode. It needs the SDK's CRC library: install the SDK editable on the Jetson (see [the journal](../../docs/JOURNAL.md#arm_sdk-moved-the-arms-but-not-the-head), "The measurements").

```bash
uv run python motion_tests/set_fsm.py --dry-run       # try the menu with a pretend robot
uv run python motion_tests/set_fsm.py eth10           # on the Jetson; robot on the gantry, remote in hand
```

`set_fsm.py` switches the FSM state (`LocoClient.SetFsmId`), one confirmed step at a time: it offers only the core states (ids below 100000, never motion clips), and you type each target twice. With `--allow-mimic` it also offers the HumanMimic players 502/503, only from Ready (4), typed by name, then watched for 15 s. It never sends Move or velocity, and Ctrl-C sends nothing: Unitree's controller keeps holding the robot between requests.
