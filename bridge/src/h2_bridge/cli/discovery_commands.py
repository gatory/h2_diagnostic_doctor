"""`h2-doctor discovery ...` commands: what inputs does the robot have?

`discovery` runs the probes (discovery/probes/) and shows the catalog: the robot's inputs by
sense (robot/inputs.py), each one seen or not, with how to reach it (discovery/catalog.py). The
flags give the raw lists instead: the DDS topics, services and actions (short names,
discovery/interfaces.py), the getters, the modes, the cameras and the microphone stream;
combine them freely, only the probes they need run; --all prints every list. `show` does the
same from a saved scan in outputs/discovery/ (works anywhere).

    h2-doctor discovery                             # listen 10 s, show the inputs by sense
    h2-doctor discovery --all                       # ... and every raw list too
    h2-doctor discovery --services                  # ... only the services: standard and Unitree RPC (/api/sport)
    h2-doctor discovery --cameras --microphones     # ... only those (no DDS wait: done in ~2 s)
    h2-doctor discovery --getters                   # ... which of Unitree's getters answer, and how fast
    h2-doctor discovery --modes                     # ... which modes (FSM states) the robot has
    h2-doctor discovery -t 5 --save                 # listen 5 s, show the inputs, save the scan
    h2-doctor discovery --save before_walk          # save it named "before_walk"

    h2-doctor discovery show                        # newest scan: the inputs by sense
    h2-doctor discovery show --cameras              # ... only its cameras
    h2-doctor discovery show before_walk            # newest scan named "before_walk"
    h2-doctor discovery show --list                 # every saved scan
    h2-doctor discovery show --participants         # one row per DDS participant
    h2-doctor discovery show --endpoints /lowcmd    # one row per writer/reader of one topic

This module only parses arguments and prints results; the logic is in
h2_bridge.discovery and the tables in discovery_tables.py.
"""

import argparse

from h2_bridge.cli import discovery_tables
from h2_bridge.cli.common import output_name
from h2_bridge.constants import RELAY_URL

SCAN_SECS = 10  # default listening time of the DDS probe

# Examples shown at the bottom of `-h`, kept next to the parsers they describe.
_DISCOVERY_EXAMPLES = f"""\
default: the robot's inputs by sense (the catalog: --catalog); the flags pick lists instead, --all prints every list
(combine freely; only the probes needed run):
  --catalog            one row per input worth building on, under its sense (sight, hearing, touch,
                       ...): seen?, its state, how to reach it; the list is robot/inputs.py
  --topics             one row per topic: its type, writer and reader counts        (DDS, -t seconds)
  --services           one row per service, standard and Unitree RPC: servers, clients,
                       and how many of its getters answer                            (DDS + getters)
  --actions            one row per action                                            (DDS)
  --getters            the getters in detail, under their service: answered?, time, answer (~2-9 s)
  --modes              the modes (FSM states) the robot lists: id, name, gear, the current one (getters)

A service is a program that answers requests (/api/sport); a getter is one read-only call
inside it (GetFsmId). Only the allowlisted getters are asked (robot_queries.QUERIES), never commands.
  --cameras            the camera relay's cameras + the Thor's video devices      (relay /health, /sys)
  --microphones        the microphone stream: packets counted ~2 s, no audio kept    (UDP multicast)

examples:
  h2-doctor discovery                             listen 10 s, show the inputs by sense
  h2-doctor discovery --all                       ... and every list
  h2-doctor discovery --services                  only the services (standard and Unitree RPC)
  h2-doctor discovery --cameras --microphones     only those: no DDS listening, done in ~2 s
  h2-doctor discovery --getters                   which getters answer (all loco ones fail in development mode)
  h2-doctor discovery --modes                     which modes the robot has, and which one it's in
  h2-doctor discovery -t 20 --save                listen 20 s, show the inputs, and save the scan
  h2-doctor discovery --save before_walk          save it as outputs/discovery/<date>/before_walk_<time>_<iface>.json
  h2-doctor discovery --relay http://thor:8090    ask the camera relay somewhere else (default {RELAY_URL})
  h2-doctor --iface eth0 discovery                listen on another interface (global option, before the group)
  h2-doctor discovery show --cameras              the same lists from the newest saved scan (see show -h)
"""

_SHOW_EXAMPLES = """\
lists (default: the inputs by sense; --all: every list; --topics / --services / --actions / --getters / --modes /
--cameras / --microphones pick):
  same as `discovery`; a list the scan didn't run says so

other views (one at a time, instead of the lists; DDS only):
  -p, --participants   one row per participant: Participant ID, process, PID, host, IP, counts
  -e, --endpoints T    one row per writer/reader of topic T, with its owner and QoS
  -l, --list           one row per saved scan file

examples:
  h2-doctor discovery show                          newest scan: the inputs by sense
  h2-doctor discovery show --services               newest scan: only its services
  h2-doctor discovery show before_walk              newest scan saved as --save before_walk
  h2-doctor discovery show snapshot_155001_eth10    one exact file (name without .json)
  h2-doctor discovery show -p                       who is on the DDS network
  h2-doctor discovery show -e /lowcmd               who writes and reads /lowcmd (rt/lowcmd works too)
"""


def register(commands):
    """Add the `discovery` group to the root parser's subcommands."""
    discovery = commands.add_parser(
        "discovery",
        help="List the robot's inputs by sense, or as raw lists: DDS topics, services, getters, cameras, ... (live, or saved)",
        description="Look for every input the robot has: listen on its DDS network for a while (topics, "
                    "services, actions, with short names), ask each query-only getter once (getters), "
                    "ask the camera relay and list the Thor's video "
                    "devices (cameras), and count the microphone stream's packets (microphones). Shows "
                    "the inputs by sense (sight, hearing, touch, balance, ...), each seen or not; the "
                    "flags pick raw lists instead. Read-only. Needs the robot's network "
                    "(see the global --iface / --domain); `show` reads saved scans.",
        epilog=_DISCOVERY_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,  # keep the examples' line breaks
    )
    _add_list_filters(discovery)
    discovery.add_argument(
        "-t", "--duration", type=float, default=SCAN_SECS, metavar="SECS",
        help="Seconds to listen on DDS; longer catches programs that announce slowly (default: %(default)s)",
    )
    discovery.add_argument(
        "--relay", default=RELAY_URL, metavar="URL",
        help="the camera relay to ask for --cameras (default: %(default)s; asked with GET only, never opens a camera)",
    )
    # --save alone      -> name "scan"
    # --save my_label   -> name "my_label"   (the folder can't be changed)
    # not given         -> None, nothing saved
    discovery.add_argument(
        "-s", "--save", nargs="?", const="scan", default=None, type=output_name, metavar="NAME",
        help="Also save the whole scan (every probe's raw result) to outputs/discovery/<date>/, "
             "optionally named NAME (default name: scan)",
    )
    # No command: scan and list. `show` is the other job.
    discovery.set_defaults(func=_cmd_scan)
    discovery_cmds = discovery.add_subparsers(dest="discovery_command", metavar="<command>")

    # h2-doctor discovery show [NAME] [--list | --participants | --endpoints TOPIC]
    # Reads outputs/discovery/ only, so it works without the robot.
    show = discovery_cmds.add_parser(
        "show",
        help="Show a saved scan from outputs/discovery/ (no robot needed)",
        description="Read a scan saved by `discovery --save` and list what it holds, like `discovery` does. "
                    "Works anywhere, e.g. on a laptop after copying outputs/ from the Thor.",
        epilog=_SHOW_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    show.add_argument(
        "name", nargs="?", default=None,
        help="which scan: a saved name (picks the newest with that name) or a full "
             "file name without .json, like snapshot_155001_eth10 (default: the newest)",
    )
    _add_list_filters(show)
    # Other views, one at a time, instead of the lists.
    view = show.add_mutually_exclusive_group()
    view.add_argument(
        "-p", "--participants", action="store_true",
        help="one row per participant (DDS connection): Participant ID, process, PID, host, IP, writer/reader counts",
    )
    view.add_argument(
        "-e", "--endpoints", metavar="TOPIC",
        help="one row per endpoint (writer or reader) of TOPIC (short name /lowcmd, or DDS name rt/lowcmd), "
             "with its owner and QoS",
    )
    view.add_argument("-l", "--list", action="store_true", help="one row per saved scan file, newest first")
    show.set_defaults(func=_cmd_show)


def _catalog_table(interfaces, getters, cameras, microphones):
    from h2_bridge.discovery.catalog import build_catalog

    return discovery_tables.catalog_table(build_catalog(interfaces, getters, cameras, microphones))


ALL_PROBES = ("dds", "getters", "cameras", "microphones")

# Each list: (the probe it needs, probes it also uses if there, its table). The table gets the needed
# probe's result, then the others' (None when missing). The DDS lists get list_interfaces(snapshot).
# The catalog needs no single probe: it takes every probe's result there is.
_LISTS = {
    "catalog": (None, ALL_PROBES, _catalog_table),
    "topics": ("dds", (), discovery_tables.topics_table),
    "services": ("dds", ("getters",), discovery_tables.services_table),  # + each service's getters, summed up
    "actions": ("dds", (), discovery_tables.actions_table),
    "getters": ("getters", (), discovery_tables.getters_table),
    "modes": ("getters", (), discovery_tables.modes_table),  # GetAvailableFsmIds, asked by the getters probe
    "cameras": ("cameras", (), discovery_tables.cameras_table),
    "microphones": ("microphones", (), discovery_tables.microphones_table),
}


def _add_list_filters(parser):
    """--catalog / --topics / --services / ... / --microphones pick lists (none given: the catalog); --all: every list."""
    for what in _LISTS:
        parser.add_argument(f"--{what}", action="store_true", help=f"list the {what} (combine freely)")
    parser.add_argument("--all", action="store_true", help="every list: the catalog, then each raw list")


def _picked(args):
    """The lists asked for, in _LISTS' order: the flags given, every list with --all, else the catalog."""
    if args.all:
        return list(_LISTS)
    return [what for what in _LISTS if getattr(args, what, False)] or ["catalog"]


def _print_lists(out, err, args, scan):
    """The picked lists from one scan; a probe that couldn't run, or wasn't in the scan, says so instead."""
    from h2_bridge.discovery.interfaces import list_interfaces

    results = dict(scan.results)
    if scan.dds:
        results["dds"] = list_interfaces(scan.dds)
    said = set()
    for what in _picked(args):
        probe, also, table = _LISTS[what]
        if probe is None:
            for failed in (p for p in also if p in scan.errors and p not in said):
                said.add(failed)
                err.print(f"[yellow]{failed}: couldn't look: {scan.errors[failed]}[/]")
            out.print(table(*(results.get(p) for p in also)))
            continue
        result = results.get(probe)
        if result is not None:
            out.print(table(result, *(results.get(p) for p in also)))
        elif probe not in said:
            said.add(probe)
            why = scan.errors.get(probe)
            err.print(f"[yellow]{probe}: couldn't look: {why}[/]" if why else f"[dim]{probe}: not in this scan[/]")


def _cmd_scan(args):
    """Handler for `h2-doctor discovery [list flags | --all] [-t SECS] [--relay URL] [--save [NAME]]`."""
    from rich.console import Console

    from h2_bridge.discovery.models import ScanSettings
    from h2_bridge.discovery.scan import run_scan
    from h2_bridge.discovery.scan_files import save_scan

    out = Console()  # stdout: the data itself
    err = Console(stderr=True)  # stderr: spinner and messages, so piping stdout stays clean

    probes = list(dict.fromkeys(p for what in _picked(args) for p in (_LISTS[what][0], *_LISTS[what][1]) if p))
    settings = ScanSettings(args.interface, args.domain_id, args.duration, args.relay)
    how_long = f" for {args.duration:g}s" if "dds" in probes else ""
    with err.status(f"Looking for {', '.join(probes)} on [bold]{args.interface}[/]{how_long}..."):
        scan = run_scan(settings, probes)

    if scan.dds is not None and not scan.dds.endpoints:
        err.print("[bold red]Nothing on DDS.[/] Check the interface and domain ID.")
    _print_lists(out, err, args, scan)

    if args.save:
        path = save_scan(scan, name=args.save)
        err.print(f"[green]Saved scan to[/] {path}")

    nothing = not scan.results or (list(scan.results) == ["dds"] and not scan.dds.endpoints)
    return 1 if nothing else 0


def _cmd_show(args):
    """Handler for `h2-doctor discovery show`.

    Picks a saved scan (newest, or newest matching `name`), prints a one-line
    summary of the run, then --participants, --endpoints TOPIC (DDS only), or the
    lists (all, or the ones picked with the list flags). --list lists the files instead.
    """
    from rich.console import Console

    from h2_bridge.discovery.interfaces import list_interfaces
    from h2_bridge.discovery.scan_files import load_scan
    from h2_bridge.discovery.interfaces import group_by_topic
    from h2_bridge.utils.output_paths import find_outputs

    out = Console()
    err = Console(stderr=True)

    files = find_outputs("discovery")  # newest first
    if not files:
        err.print("[bold red]No saved scans.[/] Save one with `discovery --save`.")
        return 1

    if args.list:
        out.print(discovery_tables.saved_table(files))
        return 0

    if args.name:
        # Match the <name> part, or the whole file name without ".json".
        matches = [f for f in files if args.name in (f.name, f.path.stem)]
        if not matches:
            names = ", ".join(sorted({f.name for f in files}))
            err.print(f"[bold red]No scan named {args.name!r}.[/] Saved names: {names}")
            return 1
        chosen = matches[0]  # newest with that name
    else:
        chosen = files[0]  # newest overall

    try:
        scan = load_scan(chosen.path)
    except ValueError as e:
        err.print(f"[bold red]{e}[/]")
        return 1

    snapshot = scan.dds
    dds = (f"DDS {scan.duration_s:g}s: {len(snapshot.participants)} participants, "
           f"{len(snapshot.endpoints)} endpoints; " if snapshot else "")
    out.print(
        f"[bold]{chosen.path.name}[/]  taken {scan.taken_at} on {scan.host}, "
        f"{scan.interface} (domain {scan.domain_id}): {dds}"
        f"probes: {', '.join(scan.results) or 'none'}" + (f" (failed: {', '.join(scan.errors)})" if scan.errors else "")
    )

    if (args.participants or args.endpoints) and snapshot is None:
        err.print("[bold red]This scan has no DDS part.[/]")
        return 1

    if args.participants:
        out.print(discovery_tables.participants_table(snapshot))
        return 0

    if args.endpoints:
        topics = group_by_topic(snapshot)  # by DDS name
        dds_name = "rt" + args.endpoints if args.endpoints.startswith("/") else args.endpoints  # short name -> DDS
        if dds_name not in topics:
            import difflib

            short = args.endpoints.startswith("/")
            names = [t.name for t in list_interfaces(snapshot).topics] if short else list(topics)  # in the form typed
            close = difflib.get_close_matches(args.endpoints, names, n=5, cutoff=0.5)
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            err.print(f"[bold red]No topic {args.endpoints!r} in this scan.[/]{hint}")
            return 1
        out.print(discovery_tables.endpoints_table(dds_name, topics[dds_name], snapshot))
        return 0

    _print_lists(out, err, args, scan)
    return 0
