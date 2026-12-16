"""Small pieces more than one command group uses: argparse types, shared options, shared lookups.

    positive                      argparse type: a number above 0 (-t, --speed, --rate)
    output_name                   argparse type: a result file's <name> part (--record, --save, --name)
    add_relay_option(parser)      the camera relay option (--relay [URL]) for commands with a live source
    add_microphone_option(parser) --microphone for commands with a live source
    open_recording(err, file)     a ReplaySource for a recording (the newest without `file`), or None after saying why
    say_poller_errors(err, source, doing)   one warning per poller a live source couldn't start

Only argparse and printing helpers: the logic stays in the packages.
"""

import argparse

from h2_bridge.constants import RELAY_URL


def positive(value):
    """argparse type: a number above 0."""
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(f"must be > 0, got {value}")
    return number


def output_name(value):
    """argparse type: the <name> part of a result file's name, checked before anything starts."""
    from h2_bridge.utils.output_paths import check_name

    try:
        return check_name(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def add_relay_option(parser):
    """--relay [URL]: also ask the camera relay how the cameras are (checkup's camera rule). Off by default."""
    parser.add_argument(
        "--relay", nargs="?", const=RELAY_URL, default=None, metavar="URL",
        help=f"also ask the camera relay how the cameras are (checkup's camera rule); "
             f"no URL: {RELAY_URL} (default: off)",
    )


def add_microphone_option(parser):
    """--microphone: also say how loud the robot's microphone is (the snapshot's `microphone`). Off by default."""
    parser.add_argument(
        "--microphone", action="store_true",
        help="also show how loud the robot's microphone is; only the level, never the sound (default: off)",
    )


def open_recording(err, file=None, doing="replay", **options):
    """A ReplaySource for `file`, or for the newest recording without one; None (after saying why) if it can't open.
    `options` go to ReplaySource (speed, step_s); `doing` is the verb in "Can't ...:"."""
    from h2_bridge.telemetry.sources.replay_source import ReplaySource

    path = file or _newest_recording(err)
    if path is None:
        return None
    try:
        return ReplaySource(path, **options)
    except (OSError, ValueError) as e:  # missing file, not a .jsonl.gz recording
        err.print(f"[bold red]Can't {doing}:[/] {e}")
        return None


def _newest_recording(err):
    """The newest recording's path (outputs/telemetry/), said on `err`; None (after saying so) if there's none."""
    from h2_bridge.telemetry.constants import EXTENSION
    from h2_bridge.utils.output_paths import find_outputs

    recordings = find_outputs("telemetry", ext=EXTENSION)  # newest first
    if not recordings:
        err.print("[bold red]No recordings[/] in outputs/telemetry/. Make one with `telemetry watch --record`.")
        return None
    path = recordings[0].path
    err.print(f"Newest recording: [bold]{path}[/]")
    return path


def say_poller_errors(err, source, doing):
    """One warning per poller `source` couldn't start, e.g. "can't ask the FSM state: ...: serving without it"."""
    for problem in getattr(source, "poller_errors", {}).values():  # a replay has none
        err.print(f"[yellow]{problem}[/]: {doing} without it")
