"""Small pieces more than one command group uses: argparse types, shared options, shared lookups.

    positive                      argparse type: a number above 0 (-t, --speed, --rate)
    output_name                   argparse type: a result file's <name> part (--record, --save, --name)
    add_relay_option(parser)      the camera relay option (--relay [URL]) for commands with a live source
    newest_recording(err)         the newest .jsonl.gz in outputs/telemetry/, or None after saying why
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


def newest_recording(err):
    """The newest recording's path (outputs/telemetry/), said on `err`; None (after saying so) if there's none."""
    from h2_bridge.telemetry.recording_format import EXTENSION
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
