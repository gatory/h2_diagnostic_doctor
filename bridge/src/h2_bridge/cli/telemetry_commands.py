"""`h2-doctor telemetry ...` commands: watch the robot's live data, record it, replay it.

    h2-doctor telemetry watch                 # the core topics, until Ctrl-C
    h2-doctor telemetry watch --record        # also save them
    h2-doctor telemetry watch -q --record     # save them without the live dashboard
    h2-doctor telemetry replay                # play the newest recording back
    h2-doctor telemetry replay FILE -s 4      # a given one, 4x faster
    h2-doctor telemetry microphone            # test one sensor (telemetry_sensors.py)
    h2-doctor telemetry cameras

This module reads the arguments and decides what runs. The logic is in h2_bridge.telemetry, and the
screen is drawn by telemetry_tables.py.
"""

import argparse

from h2_bridge.cli import telemetry_sensors
from h2_bridge.cli.common import open_recording, output_name, positive, say_poller_errors
from h2_bridge.constants import RELAY_URL

_WATCH_EXAMPLES = """\
examples:
  h2-doctor telemetry watch                              the core topics until Ctrl-C
  h2-doctor telemetry watch -t 30                        stop after 30 s
  h2-doctor telemetry watch --record                     also save them to outputs/telemetry/<date>/
  h2-doctor telemetry watch --record before_walk -t 60   save as before_walk_<time>_<iface>.jsonl.gz
  h2-doctor telemetry watch -q --record                  record without the live dashboard
  h2-doctor telemetry watch --no-cameras                 without the cameras, e.g. where no camera relay runs
  h2-doctor --iface eth0 telemetry watch                 another interface (global option, before the group)

core topics: rt/lf/lowstate, rt/lf/secondary_imu, rt/lf/bmsstate, rt/lf/mainboardstate,
             rt/dex5/left/state, rt/dex5/right/state
With --record, the microphone's level and the cameras' numbers are saved too, never sound or pictures.

dashboard (about 190 x 46 for full warning messages; at 175 they're cut short, below ~160 hidden):
  Topics       per topic: Hz over the last 2 s / expected, in checkup's verdict color (green:
               on rate, yellow: slow, red: silent or stale), Avg since the start, Last
               message age, Dropped
  Warnings     right of the hands: checkup's current findings, worst first (the same rules as
               `h2-doctor checkup`)
  Body joints  31 joints: q, dq, tau, both temperatures, mode, motorstate
  Hands        20 motors each (thumb: position only), pressure max per pad, error, power
  IMUs         pelvis, torso and both hands: rpy, gyro, accel, temperature
  Battery, Main board
  Microphone   how loud it is
  Cameras      per camera: pictures per second / asked for (in checkup's verdict color), and how
               long ago it was measured: once at the start, or "live" while someone watches it
  "?" marks a unit or meaning that isn't confirmed.
"""

_REPLAY_EXAMPLES = """\
examples:
  h2-doctor telemetry replay                   the newest recording, at the recorded pace
  h2-doctor telemetry replay --speed 4         4x faster (rates and ages stay in recording time)
  h2-doctor telemetry replay FILE              a given recording

FILE is a .jsonl.gz recording made by `telemetry watch --record`; without it,
the newest one in outputs/telemetry/ is played.
The Warnings panel runs checkup's rules live; at a high --speed they see few
polls and can miss short problems: `h2-doctor checkup --replay` is the full check.
Needs no robot or network.
"""

def register(commands):
    """Add the `telemetry` group to the root parser's subcommands."""
    telemetry = commands.add_parser(
        "telemetry",
        help="Watch, record and replay robot data; test the microphone and cameras",
        description="Watch the robot's live data (joints, IMUs, battery, main board, hands), "
                    "record it, and replay recordings. Test the microphone or the cameras on their own.",
    )
    telemetry_cmds = telemetry.add_subparsers(dest="telemetry_command", metavar="<command>", required=True)

    # h2-doctor telemetry watch [-t SECS] [--record [NAME]] [--quiet]
    watch = telemetry_cmds.add_parser(
        "watch",
        help="Live dashboard of the core topics",
        description="Subscribe to the core topics and redraw a live dashboard as data arrives. "
                    "Needs the robot's network (see the global --iface / --domain). Read-only.",
        epilog=_WATCH_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    watch.add_argument(
        "-t", "--duration", type=float, default=None, metavar="SECS",
        help="stop after SECS seconds (default: run until Ctrl-C)",
    )
    # --record alone      -> name "recording"
    # --record my_label   -> name "my_label"   (the folder can't be changed)
    # not given           -> None, nothing saved
    watch.add_argument(
        "-r", "--record", nargs="?", const="recording", default=None, type=output_name, metavar="NAME",
        help="also save the core topics to outputs/telemetry/<date>/, "
             "optionally named NAME (default name: recording)",
    )
    watch.add_argument(
        "-q", "--quiet", action="store_true",
        help="no live dashboard, just a start line and a summary (e.g. for long recordings)",
    )
    watch.add_argument(
        "--microphone", action=argparse.BooleanOptionalAction, default=True,
        help="how loud the robot's microphone is; only the level, never the sound (default: on)",
    )
    watch.add_argument(
        "--cameras", action=argparse.BooleanOptionalAction, default=True,
        help="how the cameras are, from the camera relay; only numbers, never pictures (default: on)",
    )
    watch.add_argument(
        "--relay", default=RELAY_URL, metavar="URL", help="the camera relay's address (default: %(default)s)",
    )
    watch.set_defaults(func=_cmd_watch)

    # h2-doctor telemetry replay [FILE] [--speed X]
    replay = telemetry_cmds.add_parser(
        "replay",
        help="Play back a recording in the same live dashboard",
        description="Play a recording back at its original pace (times --speed) in the same "
                    "dashboard as watch: the newest one, or FILE.",
        epilog=_REPLAY_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    replay.add_argument(
        "file", nargs="?", default=None, metavar="FILE",
        help=".jsonl.gz recording made by `telemetry watch --record` (default: the newest in outputs/telemetry/)",
    )
    replay.add_argument(
        "-s", "--speed", type=positive, default=1.0, metavar="X",
        help="playback speed, e.g. 4 = 4x faster, 0.5 = half speed (default: %(default)s)",
    )
    replay.set_defaults(func=_cmd_replay)

    telemetry_sensors.register(telemetry_cmds)  # microphone, cameras


def _cmd_watch(args):
    """Handler for `h2-doctor telemetry watch [-t SECS] [--record [NAME]] [--quiet] [--no-microphone]
    [--no-cameras] [--relay URL]`.

    Returns 1 if DDS can't start, a topic can't be subscribed to, or no data arrived.
    """
    import contextlib

    from rich.console import Console

    from h2_bridge.dds_setup import DDSError
    from h2_bridge.telemetry.core_topics import CORE_TOPICS
    from h2_bridge.telemetry.recording_format import RecordingWriter
    from h2_bridge.telemetry.sources.base_source import TopicError
    from h2_bridge.telemetry.sources.live_source import LiveSource

    err = Console(stderr=True)
    try:
        with (
            LiveSource(args.interface, args.domain_id, CORE_TOPICS, microphone=args.microphone,
                       relay=args.relay if args.cameras else None) as source,
            RecordingWriter(source, args.record) if args.record else contextlib.nullcontext() as recorder,
        ):
            say_poller_errors(err, source, "watching")
            saving = f" to [bold]{recorder.path}[/]" if recorder else ""
            err.print(f"Watching the {len(CORE_TOPICS)} core topics on [bold]{args.interface}[/] "
                      f"(domain {args.domain_id}){saving}. Ctrl-C to stop.")
            meter = _play(source, recorder, args.duration, show_table=not args.quiet)
    except (TopicError, DDSError) as e:
        err.print(f"[bold red]Can't watch:[/] {e}")
        return 1

    _print_summary(err, source.topics, meter, source.dropped, recorder)
    if not any(meter.total[topic] for topic in source.topics):  # our own pollers' messages don't count
        err.print("[bold red]No data received.[/] Check the interface and domain ID.")
        return 1
    return 0


def _cmd_replay(args):
    """Handler for `h2-doctor telemetry replay [FILE] [--speed X]`.

    Plays the recording in the same dashboard as watch, then says how it ended (footer, or cut off).
    Returns 1 if there's no recording, or the file can't be read.
    """
    from rich.console import Console

    err = Console(stderr=True)
    source = open_recording(err, args.file, speed=args.speed)
    if source is None:
        return 1

    header = source.header
    err.print(f"Replaying {len(source.topics)} topic(s) recorded {header.get('started', '?')} on "
              f"[bold]{header.get('host', '?')}[/] ({header.get('interface', '?')}) at {args.speed:g}x. "
              "Ctrl-C to stop.")
    with source:
        meter = _play(source, None, None, show_table=True)

    recorded_hz = (source.footer or {}).get("avg_hz")  # None: no footer, or one from before avg_hz
    _print_summary(err, source.topics, meter, None, None, recorded_hz)
    _print_ending(err, source)
    return 0


def _print_ending(err, source):
    """How the recording ended: its footer, or that it has none. Nothing if playback stopped before the end."""
    footer = source.footer
    if footer:
        dropped = sum(footer.get("dropped", {}).values())
        err.print(f"Recording ended cleanly: {footer.get('messages', '?')} messages over "
                  f"{footer.get('duration_s', '?')} s, {dropped} dropped while recording.")
        if footer.get("avg_hz") is None:
            err.print("[dim]This recording's footer has no average rates (made before they were saved).[/]")
    elif source.done:
        err.print("[yellow]No footer:[/] the recorder didn't close cleanly"
                  + (" (the file is cut off)." if source.truncated else "."))


def _play(source, recorder, duration, show_table):
    """Run the poll loop on `source` with this command's consumers; return the RateMeter.

    The snapshot builder always runs, because it counts the messages and their rates. The recorder runs
    if there is one, and `show_table` adds checkup and the live dashboard.
    """
    from rich.console import Console
    from rich.live import Live

    from h2_bridge.checkup.engine import Checkup
    from h2_bridge.telemetry.poll_loop import run
    from h2_bridge.telemetry.snapshot import SnapshotBuilder

    builder = SnapshotBuilder(source.topics, source.dropped)
    consumers = [builder] + ([recorder] if recorder else [])
    if not show_table:
        run(source, consumers, duration)
        return builder.meter
    checkup = Checkup(builder)
    dashboard = _Dashboard(builder, checkup)
    with Live(dashboard.render(source.now()), console=Console(), auto_refresh=False) as live:
        dashboard.live = live
        run(source, consumers + [checkup, dashboard], duration)
    return builder.meter


class _Dashboard:
    """Poll-loop consumer that redraws the live dashboard after every batch."""

    def __init__(self, builder, checkup):
        self.builder = builder  # both must come before this in the consumer list
        self.checkup = checkup
        self.live = None  # the rich Live it draws into, set once it's open

    def add(self, messages, now):
        self.live.update(self.render(now), refresh=True)

    def render(self, now):
        from h2_bridge.cli import telemetry_tables

        return telemetry_tables.dashboard(self.builder.snapshot(now), self.checkup)


def _print_summary(err, topics, meter, dropped, recorder, recorded_hz=None):
    """One line per topic: messages, average rate (vs expected for core topics; vs the
    recording's own average on a replay), drops (live only); then where the recording went."""
    for topic, spec in topics.items():
        avg = meter.average_hz(topic)
        rate = "   -  Hz" if avg is None else f"{avg:6.2f} Hz"
        if spec.expected_hz:
            rate += f" / {spec.expected_hz:g} expected"
        if recorded_hz and recorded_hz.get(topic) is not None:
            rate += f" · {recorded_hz[topic]:g} Hz when recorded"
        lost = f"  [red]{dropped[topic]} dropped[/]" if dropped and dropped[topic] else ""
        err.print(f"  {topic:<28} {meter.total.get(topic, 0):>8} messages  avg {rate}{lost}")
    if recorder:
        err.print(f"Saved {recorder.count} messages to [bold]{recorder.path}[/]")
