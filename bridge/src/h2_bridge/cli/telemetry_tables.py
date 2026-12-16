"""The live dashboard for `h2-doctor telemetry watch` and `replay`: the robot's data on one screen.

    dashboard(snapshot, checkup)   -> one rich renderable, redrawn each poll
                                     (telemetry.snapshot.Snapshot, checkup.engine.Checkup or None)

Layout (about 190 x 46 to show the warnings' full messages; narrower, they get cut short):

    ┌ Topics (row per topic) ┬ Battery ─────┬ Main board ┬ Cameras ┐
    │                        │              ├ Microphone │         │
    ├ Body joints (31) ──────┼ Hands: joint x left │ right ┬ Warnings ┐
    │                        ├ IMUs: pelvis · torso · hands ┤ (checkup) │

Every panel is as wide as its content, so values sit next to their labels. The
Warnings panel takes the width that's left.

The functions here return rich objects; cli/telemetry_commands.py prints them.

Three rules:
- No verdicts of its own. Verdicts come from checkup: the topic colors and the
  Warnings panel. Everything else is shown as numbers. A "?" marks a unit or meaning that isn't confirmed
  (docs/robot_findings.md).
- One style per kind of text, everywhere, so a title never looks like a value:
  HEADER for column titles, LABEL for row labels and field names, plain for
  values, DIM for units, "?", legends and placeholders. The one exception: the
  two hands' values are LEFT and RIGHT, so the sides can't be mixed up.
- Only drawing happens here. The values come from telemetry/snapshot.py.
"""

from rich import box
from rich.console import Group
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from h2_bridge.checkup.models import Status
from h2_bridge.cli.telemetry_sensors_tables import level_bar
from h2_bridge.robot import joints, sensors
from h2_bridge.telemetry.constants import BATTERY, CAMERA_TOPIC, HANDS, LOWSTATE, MAIN_BOARD, MIC_TOPIC

# Text styles (see the module docstring). Values have no style: plain text.
HEADER = "bold cyan"  # column titles
LABEL = "bold magenta"  # row labels and field names
DIM = "dim"  # units, "?", legends, placeholders
LEFT = "orange1"  # the left hand's values (hands and IMU panels)
RIGHT = "dodger_blue1"  # the right hand's values; clearly blue, not the HEADER cyan

# Checkup verdicts: the color of a topic's rate, and of a finding's status in the Warnings panel.
VERDICT = {Status.PASS: "green", Status.WARN: "yellow", Status.FAIL: "bold red"}

# The Warnings panel lists at most this many findings (worst first), then "and N more":
# about as many as fit beside the hands and IMUs.
_MAX_WARNINGS = 30

FSM_STALE_S = 3.0  # older = unknown; same value in the dashboard's FSMStateBlock.tsx

_MIC_BAR_WIDTH = 30

_WAITING = f"[{DIM}]waiting for data...[/]"


def dashboard(snap, checkup=None):
    """The whole screen for one Snapshot; `checkup` (the engine, run on the same snapshots) gives the verdicts."""
    # Grids without expand or ratios: each column is as wide as its widest panel.
    board = Table.grid()  # one column: both panels get the same width
    board.add_row(_safe(_board_panel, "Main board", snap.board, MAIN_BOARD in snap.bad))
    board.add_row(_microphone_panel(snap.microphone, MIC_TOPIC in snap.bad))

    top = Table.grid(padding=(0, 1))
    for _ in range(3):
        top.add_column(no_wrap=True)  # in a narrow terminal only the cameras get cut
    top.add_column()
    top.add_row(_topics_panel(snap, checkup),
                _safe(_battery_panel, "Battery", snap.battery, BATTERY in snap.bad),
                board,
                _cameras_panel(snap.cameras, CAMERA_TOPIC in snap.bad, checkup))

    right = Table.grid()  # one column: the hands and IMUs panels get the same width
    right.add_row(_hands_panel(snap))
    right.add_row(_imu_panel(snap))

    # Body and hands keep their natural widths (their numbers never get cut); the
    # Warnings panel on the right takes what's left, shortening its messages if it must.
    middle = Table.grid(padding=(0, 1), expand=True)
    middle.add_column()
    middle.add_column()
    middle.add_column(ratio=1, min_width=24)
    # The body panel draws its rows with dashes before data, so it keeps its width and
    # the hands and IMUs don't jump sideways when the first message arrives.
    middle.add_row(_body_panel(snap.body, LOWSTATE in snap.bad, snap.fsm), right, _warnings_panel(checkup))

    return Group(top, middle)


# ---------------------------------------------------------------- Panels: plain values -> rich


def _safe(build, title, part, bad):
    """build(part), or a placeholder panel titled `title`: "(unexpected message shape)"
    if the topic's newest message couldn't be read (`bad`), "waiting for data" while
    there's none yet (`part` None)."""
    if bad:
        return _bad_shape(title)
    if part is None:
        return Panel(_WAITING, title=title, title_align="left", border_style=DIM)
    return build(part)


def _bad_shape(title):
    return Panel(f"[{DIM}](unexpected message shape)[/]", title=title, title_align="left", border_style="yellow")


def _topics_panel(snap, checkup):
    """One row per topic: rate (recent / expected), average, time since the last message, drops (live only).

    The rate is colored by checkup's verdict on the topic (green ok, yellow slow,
    red silent or stale), plain before it has one.
    """
    live = any(status.dropped is not None for status in snap.topics.values())
    table = _table(expand=False)
    table.add_column("topic", style=LABEL, no_wrap=True)
    for name in ("Hz", "Avg", "Last") + (("Drop",) if live else ()):
        table.add_column(name, justify="right", no_wrap=True)
    for name, status in snap.topics.items():
        verdict = checkup.status_of("topic_flow", name) if checkup else None
        failing = verdict == Status.FAIL
        row = [name.removeprefix("rt/"),
               _rate_cell(status.hz, status.expected_hz, verdict),
               _avg_cell(status.avg_hz),
               _age_cell(status.age_s, failing)]
        if live:
            n = status.dropped or 0
            row.append("[green]0[/]" if n == 0 else f"[bold red]{n}[/]")
        table.add_row(*row)

    subtitle = _legend("Hz: last 2s / expected · Avg: since start")
    if live and sum(status.dropped or 0 for status in snap.topics.values()):
        subtitle = "[bold red]messages dropped: rates read low[/]"
    return Panel(table, title="Topics", title_align="left", subtitle=subtitle, subtitle_align="left")


def _warnings_panel(checkup):
    """checkup's current findings (debounced), worst first; "none" when everything passes."""
    title = "Warnings"
    if checkup is None:
        return Panel(f"[{DIM}](checkup not running)[/]", title=title, title_align="left", border_style=DIM)
    findings = checkup.findings()
    if not findings:
        body = "[green]none[/]" if checkup.started is not None else _WAITING
        return Panel(body, title=title, title_align="left",
                     subtitle=_legend("from checkup's rules"), subtitle_align="left")
    table = Table.grid(padding=(0, 1))
    # Status and subject share one column at full width (rich would drop a narrow status
    # column first when space runs out); only the message is shortened ("...").
    subject_width = max(len(f.subject.removeprefix("rt/")) for f in findings)
    table.add_column(no_wrap=True, min_width=5 + subject_width)  # "FAIL lf/lowstate"
    table.add_column(overflow="ellipsis", no_wrap=True, ratio=1)  # message
    for f in findings[:_MAX_WARNINGS]:
        subject = f.subject.removeprefix("rt/").ljust(subject_width)
        table.add_row(f"[{VERDICT[f.status]}]{f.status.value.upper()}[/] [{LABEL}]{subject}[/]", f.message)
    extra = len(findings) - _MAX_WARNINGS
    parts = [table] + ([f"[{DIM}]... and {extra} more[/]"] if extra > 0 else [])
    worst = VERDICT[findings[0].status]
    return Panel(Group(*parts), title=f"{title} ({len(findings)})", title_align="left", border_style=worst,
                 subtitle=_legend("full report: h2-doctor checkup"), subtitle_align="left")


def _body_panel(body, bad, fsm=None):
    """The 31 joints; with no data yet (None), their names with dashes, at the same width. FSM state in the title."""
    # The FSM first: a long title (AB mode's note) is cut at the end, and this is the part to keep.
    title = "Body joints" if fsm is None else f"Body joints · {_kv('FSM', _fsm_text(fsm))}"
    if bad:
        title += f" · [{DIM}](unexpected message shape)[/]"
    elif body is None:
        title += f" · {_WAITING}"
    else:
        # Field meanings: Unitree's H2 SDK docs, LowState_ (docs/robot_findings.md).
        ab = body.mode_pr == joints.MODE_AB
        mode_pr = f"{body.mode_pr} ({'AB: * = raw motor position, not an angle' if ab else 'PR'})"
        title += (f" · {_kv('mode_pr', mode_pr)} · {_kv('model', body.mode_machine)} · "
                  f"{_kv('up', f'{body.tick / 1000:.0f} s')}")

    table = _table(expand=False)
    table.add_column("#", justify="right", style=DIM, no_wrap=True, min_width=2)
    table.add_column("joint", style=LABEL, no_wrap=True)
    for name, width in (("q", 5), ("dq", 5), ("tau", 5), ("T °C", 5), ("m/err", 5)):
        table.add_column(name, justify="right", no_wrap=True, min_width=width)
    if body is None:
        for slot, (name, *_) in enumerate(joints.BODY_JOINTS):
            table.add_row(str(slot), name, *[f"[{DIM}]-[/]"] * 5)
    else:
        for j in body.joints:
            raw = ab and j.slot in joints.PR_LINKAGE_JOINTS
            table.add_row(str(j.slot), j.name + (" *" if raw else ""), _num(j.q, 2), _num(j.dq, 2), _num(j.tau, 1),
                          "/".join(map(str, j.temperatures)), f"{j.mode}/{_err(j.motorstate)}")
    return Panel(table, title=title, title_align="left", expand=False,
                 subtitle=_legend("q rad · dq rad/s · tau N·m? · T surface/winding · m/err: mode?/errors"),
                 subtitle_align="left")


def _err(motorstate):
    """A motor's error bits: '0' when clear, else hex (named in the Warnings panel: robot/motors.py)."""
    return "0" if not motorstate else f"0x{motorstate:X}"


def _hands_panel(snap):
    """Both hands in one table: one row per finger joint, the left hand's values, a divider, then the right's.

    One shared joint column keeps it narrow. A hand with no data yet shows dim dashes.
    """
    if any(topic in snap.bad for topic in HANDS.values()):
        return _bad_shape("Hands")
    left, right = snap.hands["left"], snap.hands["right"]

    columns = (("q", 5), ("dq", 5), ("tau", 5), ("T", 2), ("m/err", 5))
    table = _table(expand=False)  # natural width: the numbers sit right next to the joint names
    table.collapse_padding = True  # 1 space between columns, not 2: room for both hands and the divider
    table.add_column("joint", style=LABEL, no_wrap=True)
    for side, style in (("left", LEFT), ("right", RIGHT)):
        if side == "right":
            table.add_column("│", style=DIM, header_style=DIM, no_wrap=True)  # divider between the hands
        for name, width in columns:
            table.add_column(name, justify="right", no_wrap=True, min_width=width, style=style)
    for slot, (name, *_) in enumerate(joints.HAND_JOINTS):
        cells = [name]
        for side, hand in (("left", left), ("right", right)):
            if side == "right":
                cells.append("│")
            if hand is None:
                cells += [f"[{DIM}]-[/]"] * len(columns)
                continue
            m = hand.motors[slot]
            cells += [_num(m.q, 2), _num(m.dq, 2), _num(m.tau, 2),
                      f"[{DIM}]-[/]" if m.temperature is None else str(m.temperature), f"{m.mode}/{_err(m.motorstate)}"]
        table.add_row(*cells)

    lines = []
    for side, style, hand in (("left ", LEFT, left), ("right", RIGHT, right)):
        side = f"[bold {style}]{side}[/]"
        if hand is None:
            lines.append(f"{side} {_WAITING}")
            continue
        lines.append(f"{side} {_kv('error', list(hand.error))} · "
                     f"{_kv('power', _num(hand.power_v, 2))}{_unit(' V?')} {_num(hand.power_a, 3)}{_unit(' A?')} · "
                     f"{_kv('system', _num(hand.system_v, 2))}{_unit(' V?')}")
        lines.append(f"{side} {_kv('pads max', ' '.join(f'{p:.0f}' for p in hand.pad_max))}{_unit(' ?')}")
    return Panel(Group(table, *lines), title=f"Hands · [{LEFT}]left[/] │ [{RIGHT}]right[/]", title_align="left",
                 subtitle=_legend("T °C? (thumb: none) · m/err: mode?/error bits · pads: max of 16"),
                 subtitle_align="left")


def _table(expand=True):
    """A table with no column borders: they cost 3 characters a column, which this screen can't spare."""
    return Table(box=box.SIMPLE_HEAD, expand=expand, show_edge=False, header_style=HEADER,
                 pad_edge=False, padding=(0, 1))


def _imu_panel(snap):
    """Pelvis (inside lowstate), torso (secondary_imu), and each hand's IMU, side by side."""
    hands = snap.hands
    fields = {
        "pelvis": snap.body and snap.body.imu,
        "torso": snap.torso_imu,
        "left hand": hands["left"] and hands["left"].imu,
        "right hand": hands["right"] and hands["right"].imu,
    }

    table = _table(expand=False)
    table.add_column("", style=LABEL, no_wrap=True, min_width=5)
    side_style = {"left hand": LEFT, "right hand": RIGHT}
    for name in fields:
        style = side_style.get(name, "")
        table.add_column(name, justify="right", no_wrap=True, min_width=17,  # "+0.00 +0.00 +0.00"
                         style=style, header_style=f"bold {style}" if style else HEADER)
    for key, label in (("rpy", "rpy"), ("gyro", "gyro"), ("accel", "accel"), ("temperature", "temp?")):
        cells = []
        for imu in fields.values():
            if imu is None:
                cells.append(f"[{DIM}]-[/]")
            elif key == "temperature":
                cells.append(str(imu.temperature))
            else:
                cells.append(" ".join(_num(v, 2) for v in getattr(imu, key)))
        table.add_row(label, *cells)
    return Panel(table, title="IMUs", title_align="left",
                 subtitle=_legend("rad · rad/s · m/s² · pelvis - torso = the waist's rotation"),
                 subtitle_align="left")


def _battery_panel(b):
    table = _fields_grid()
    table.add_row("charge", f"{b.soc}{_unit('%')} · {_kv('health', b.soh)}{_unit('%')}")
    table.add_row("voltage", f"{b.volts:.2f}{_unit(' V')} · {_kv('current', b.current)}{_unit(' mA?')}")
    table.add_row("cells", f"{b.cell_min}-{b.cell_max}{_unit(' mV')} · "
                           f"{_kv('spread', b.cell_spread)}{_unit(' mV')}")
    table.add_row("temps", " ".join(map(str, b.temperatures)) + _unit(" °C?"))
    table.add_row("cycles", f"{b.cycle} · {_kv('version', b.version)}")
    table.add_row("state", " ".join(map(str, b.state)) + _unit(" ?"))
    return Panel(table, title="Battery", title_align="left",
                 subtitle=_legend(f"{sensors.NUM_BMS_CELLS} cells"), subtitle_align="left")


def _board_panel(board):
    table = _fields_grid()
    table.add_row("temps", " ".join(map(str, board.temperatures)) + _unit(" °C?"))
    table.add_row("fans", " ".join(map(str, board.fans)) + _unit(" ?"))
    table.add_row("state", " ".join(map(str, board.state)) + _unit(" ?"))
    table.add_row("value", " ".join(_num(v, 2) for v in board.value) + _unit(" ?"))
    return Panel(table, title="Main board", title_align="left",
                 subtitle=_legend("which part each temp is: unknown"), subtitle_align="left")


def _microphone_panel(microphone, bad):
    """How loud the microphone is. "no data" also when it's switched off, or the recording has none."""
    title = "Microphone"
    if bad:
        return _bad_shape(title)
    if microphone is None:
        return Panel(f"[{DIM}]no data[/]", title=title, title_align="left", border_style=DIM)
    if not microphone.listening:
        body = f"[{DIM}]can't listen:[/] {escape(microphone.error or '?')}"
    elif microphone.level is None:
        body = f"[{DIM}]no sound data (off? L1 + L2 switches)[/]"
    else:
        body = f"{level_bar(microphone.level, _MIC_BAR_WIDTH)} {microphone.level:4.0f}{_unit(' dBFS')}"
    return Panel(body, title=title, title_align="left")


def _cameras_panel(cameras, bad, checkup):
    """One row per camera: pictures per second (measured / asked for), and how long ago it was measured.

    The rate is colored by checkup's verdict on the camera. "no data" also when cameras are
    switched off, or the recording has none.
    """
    title = "Cameras"
    if bad:
        return _bad_shape(title)
    if cameras is None:
        return Panel(f"[{DIM}]no data[/]", title=title, title_align="left", border_style=DIM)
    if not cameras.reachable:
        return Panel(f"[{DIM}]relay doesn't answer:[/]\n{escape(cameras.error or '?')}", title=title, title_align="left")
    table = _table(expand=False)
    table.add_column("camera", style=LABEL, no_wrap=True)
    for name in ("fps", "seen"):
        table.add_column(name, justify="right", no_wrap=True)
    for c in cameras.cameras:
        verdict = checkup.status_of("cameras", c.label) if checkup else None
        if not c.ok or c.fps is None:
            rate = "no picture"
        elif c.frozen:
            rate = "frozen"
        else:
            rate = f"{c.fps:.1f}" + (f" / {c.requested_fps:g}" if c.requested_fps else "")
        style = VERDICT.get(verdict)
        seen = "live" if c.watched else "-" if c.age_s is None else f"{c.age_s:.0f}s"
        table.add_row(c.label, f"[{style}]{rate}[/]" if style else rate, seen)
    return Panel(table, title=title, title_align="left",
                 subtitle=_legend("fps: seen / wanted"), subtitle_align="left")


def _fields_grid():
    """Two columns, LABEL then value: for panels that are a list of fields rather than a table."""
    table = Table.grid(padding=(0, 2))
    table.add_column(style=LABEL, no_wrap=True)
    table.add_column()
    return table


def _fsm_text(fsm):
    """"4 FixStand", "no answer", "no loco service" (3102: e.g. development mode), or the age when
    the poller has stopped answering in time."""
    from h2_bridge.robot_queries import NO_SERVICE

    if fsm.age_s > FSM_STALE_S:
        return f"[{DIM}]none for {fsm.age_s:.0f} s[/]"
    if fsm.code == NO_SERVICE:
        return f"[{DIM}]no loco service[/]"
    if not fsm.answered:
        return f"[{DIM}]no answer[/]"
    return f"{fsm.fsm_id} {escape(fsm.name or '?')}"


def _kv(label, value):
    """'label value' with the label styled as a field name, for fields inside a line of text."""
    return f"[{LABEL}]{label}[/] {value}"


def _unit(text):
    """A unit, '?' or note after a value, dimmed so the number stands out."""
    return f"[{DIM}]{text}[/]"


def _legend(text):
    """A panel subtitle explaining units: dimmed, so it never reads as data."""
    return f"[{DIM}]{text}[/]"


# ---------------------------------------------------------------- Cells


def _num(value, decimals=3):
    """A float as fixed-width text; NaN/inf (None after msg_to_dict) as a dim 'NaN'."""
    if value is None:
        return f"[{DIM}]NaN[/]"
    return f"{value:+.{decimals}f}"


def _age_cell(age, failing):
    """'0.0s' since the newest message; red when checkup fails the topic, '-' before the first."""
    if age is None:
        return "-"
    text = f"{age:.1f}s"
    return f"[red]{text}[/]" if failing else text


def _avg_cell(hz):
    """Average rate since the start; '-' until a topic has 2 messages."""
    return f"[{DIM}]-[/]" if hz is None else f"{hz:.1f}"


def _rate_cell(hz, expected, verdict):
    """'20.1 / 20' in checkup's verdict color (green, yellow, red); plain with no verdict yet."""
    text = f"{hz:.1f}" if expected is None else f"{hz:.1f} / {expected:g}"
    style = VERDICT.get(verdict)
    if style:
        return f"[{style}]{text}[/]"
    return text if hz else f"[{DIM}]{text}[/]"
