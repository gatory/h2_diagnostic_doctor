"""`h2-doctor discovery ...` commands: inspect what's on the DDS network.

`discovery` listens on the network (needs the robot) and lists the interfaces it saw:
topics, services and actions, with short names (discovery/interfaces.py). `show`
lists the same from a saved snapshot in outputs/discovery/ (works anywhere).
Both list everything; --topics / --services / --actions keep only those (combine them freely).

    h2-doctor discovery                             # listen 10 s, list everything
    h2-doctor discovery --services                  # ... only the services: standard and Unitree RPC (/api/loco)
    h2-doctor discovery --topics --actions          # ... only the topics and the actions
    h2-doctor discovery -t 5 --save                 # listen 5 s, list everything, save the snapshot
    h2-doctor discovery --save before_walk          # save it named "before_walk"

    h2-doctor discovery show                        # newest snapshot: everything
    h2-doctor discovery show --services             # ... only its services
    h2-doctor discovery show before_walk            # newest snapshot named "before_walk"
    h2-doctor discovery show --list                 # every saved snapshot
    h2-doctor discovery show --participants         # one row per participant (DDS connection)
    h2-doctor discovery show --endpoints /lowcmd    # one row per writer/reader of one topic

    h2-doctor discovery modes                       # ask Unitree's services which mode the robot is in

This module only parses arguments and prints results; the logic is in
h2_bridge.discovery and the tables in discovery_tables.py.
"""

import argparse

from h2_bridge.cli import discovery_tables
from h2_bridge.cli.common import output_name

# Examples shown at the bottom of `-h`, kept next to the parsers they describe.
SCAN_SECS = 10  # default listening time of a scan

_DISCOVERY_EXAMPLES = """\
examples:
  h2-doctor discovery                             listen 10 s, list everything: topics, services, actions
  h2-doctor discovery --services                  listen 10 s, list only the services (standard and Unitree RPC)
  h2-doctor discovery --topics --actions          listen 10 s, list only the topics and the actions
  h2-doctor discovery -t 20 --save                listen 20 s, list everything, and save the snapshot
  h2-doctor discovery --save before_walk          save it as outputs/discovery/<date>/before_walk_<time>_<iface>.json
  h2-doctor --iface eth0 discovery                listen on another interface (global option, before the group)
  h2-doctor discovery show --services             the same lists from the newest saved snapshot (see show -h)
"""

_SHOW_EXAMPLES = """\
lists (default: all three; --topics / --services / --actions keep only those, combine freely):
  topics               one row per topic: its type, writer and reader counts
  services             one row per service, standard and Unitree RPC: type, servers, clients
  actions              one row per action

other views (one at a time, instead of the lists):
  -p, --participants   one row per participant: Participant ID, process, PID, host, IP, counts
  -e, --endpoints T    one row per writer/reader of topic T, with its owner and QoS
  -l, --list           one row per saved snapshot file

examples:
  h2-doctor discovery show                          newest snapshot: everything
  h2-doctor discovery show --services               newest snapshot: only its services
  h2-doctor discovery show before_walk              newest snapshot saved as --save before_walk
  h2-doctor discovery show snapshot_155001_eth10    one exact file (name without .json)
  h2-doctor discovery show -p                       who is on the network
  h2-doctor discovery show -e /lowcmd               who writes and reads /lowcmd (rt/lowcmd works too)
"""

_MODES_EXAMPLES = """\
examples:
  h2-doctor discovery modes                  ask every query once (motion clips summed up)
  h2-doctor discovery modes --all            ... and list every motion clip FSM too
  h2-doctor discovery modes --timeout 3      wait longer for slow answers
  h2-doctor discovery modes --watch          print the FSM state each time it changes, until Ctrl-C
  h2-doctor discovery modes --map            step through Zero torque, Damp, Ready, Walk 1, Walk 2:
                                             put the robot in each with the remote, press Enter,
                                             and get (and save) which FSM id each one is

--watch and --map only read: change modes with the remote as usual (on the gantry).

Each query is one request to a Unitree service (rt/api/<service>/request).
"service not running" means nothing listens there (e.g. the loco queries in
development mode, where Unitree's walking controller is off); "no answer
(timeout)" means the service is there but didn't reply in time.
"""


def register(commands):
    """Add the `discovery` group to the root parser's subcommands."""
    discovery = commands.add_parser(
        "discovery",
        help="List what's on the DDS network: topics, services, actions (live, or from saved snapshots)",
        description="Listen on the robot's DDS network for a while, then list every topic, service and action "
                    "seen, with short names (or only the ones picked with --topics / --services / --actions). "
                    "Needs the robot's network (see the global --iface / --domain); `show` reads saved ones.",
        epilog=_DISCOVERY_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,  # keep the examples' line breaks
    )
    _add_interface_filters(discovery)
    discovery.add_argument(
        "-t", "--duration", type=float, default=SCAN_SECS, metavar="SECS",
        help="Seconds to listen; longer catches programs that announce slowly (default: %(default)s)",
    )
    # --save alone      -> name "snapshot"
    # --save my_label   -> name "my_label"   (the folder can't be changed)
    # not given         -> None, nothing saved
    discovery.add_argument(
        "-s", "--save", nargs="?", const="snapshot", default=None, type=output_name, metavar="NAME",
        help="Also save the full snapshot to outputs/discovery/<date>/, "
             "optionally named NAME (default name: snapshot)",
    )
    # No command: scan and list. `show` and `modes` are the other jobs.
    discovery.set_defaults(func=_cmd_scan)
    discovery_cmds = discovery.add_subparsers(dest="discovery_command", metavar="<command>")

    # h2-doctor discovery show [NAME] [--list | --participants | --endpoints TOPIC]
    # Reads outputs/discovery/ only, so it works without the robot.
    show = discovery_cmds.add_parser(
        "show",
        help="Show a saved snapshot from outputs/discovery/ (no robot needed)",
        description="Read a snapshot saved by `discovery --save` and list what it holds, like `discovery` does. "
                    "Works anywhere, e.g. on a laptop after copying outputs/ from the Thor.",
        epilog=_SHOW_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    show.add_argument(
        "name", nargs="?", default=None,
        help="which snapshot: a saved name (picks the newest with that name) or a full "
             "file name without .json, like snapshot_155001_eth10 (default: the newest)",
    )
    _add_interface_filters(show)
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
    view.add_argument("-l", "--list", action="store_true", help="one row per saved snapshot file, newest first")
    show.set_defaults(func=_cmd_show)

    # h2-doctor discovery modes [--timeout SECS]
    modes = discovery_cmds.add_parser(
        "modes",
        help="Ask Unitree's services which mode the robot is in (query-only)",
        description="Send each allowlisted query (h2_bridge/robot_queries.py) once and print the answers: "
                    "motion switcher mode, FSM id and mode, available FSMs, balance mode, heights, arm_sdk. "
                    "Query-only: nothing on the robot changes. Needs the robot's network.",
        epilog=_MODES_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    modes.add_argument(
        "--timeout", type=float, default=1.0, metavar="SECS",
        help="how long to wait for each answer (default: %(default)s)",
    )
    modes.add_argument(
        "--all", action="store_true",
        help="list every motion clip FSM (ids 100000+); by default they're summed up in one line",
    )
    # One of: the one-shot table (default), --watch or --map.
    how = modes.add_mutually_exclusive_group()
    how.add_argument(
        "-w", "--watch", action="store_true",
        help="ask for the FSM state once a second and print a line each time it changes, until Ctrl-C",
    )
    how.add_argument(
        "-m", "--map", action="store_true",
        help="guided: put the robot in each gear (Zero torque, Damp, Ready, Walk 1, Walk 2) with the "
             "remote, press Enter, and get which FSM id it is; saved to outputs/discovery/",
    )
    modes.set_defaults(func=_cmd_modes)


def _add_interface_filters(parser):
    """--topics / --services / --actions: keep only those lists (none given: all of them)."""
    for what in _LIST_TABLES:
        parser.add_argument(f"--{what}", action="store_true", help=f"list the {what} (combine freely; default: all)")


def _print_interfaces(out, args, snapshot):
    """The lists picked with --topics / --services / --actions (all of them if none was), from one snapshot."""
    from h2_bridge.discovery.interfaces import list_interfaces

    found = list_interfaces(snapshot)
    picked = [what for what in _LIST_TABLES if getattr(args, what, False)] or list(_LIST_TABLES)
    for what in picked:
        out.print(_LIST_TABLES[what](found))


def _cmd_scan(args):
    """Handler for `h2-doctor discovery [--topics] [--services] [--actions] [-t SECS] [--save [NAME]]`."""
    from rich.console import Console

    from h2_bridge.discovery.collect import collect_snapshot
    from h2_bridge.discovery.snapshot_files import save_snapshot

    out = Console()  # stdout: the data itself
    err = Console(stderr=True)  # stderr: spinner and messages, so piping stdout stays clean

    with err.status(f"Discovering on [bold]{args.interface}[/] (domain {args.domain_id}) for {args.duration}s..."):
        snapshot = collect_snapshot(args.interface, args.domain_id, secs=args.duration)

    if not snapshot.endpoints:
        err.print("[bold red]Nothing discovered.[/] Check the interface and domain ID.")
        return 1

    _print_interfaces(out, args, snapshot)

    if args.save:
        path = save_snapshot(snapshot, name=args.save)
        err.print(f"[green]Saved snapshot to[/] {path}")

    return 0


_LIST_TABLES = {
    "topics": discovery_tables.topics_table,
    "services": discovery_tables.services_table,
    "actions": discovery_tables.actions_table,
}


def _cmd_modes(args):
    """Handler for `h2-doctor discovery modes [--watch | --map]`.

    Default: one round of the allowlisted queries, as a table. Returns 1 if DDS can't
    start or no query got an answer (for --watch / --map: if the FSM list can't be read).
    """
    from rich.console import Console

    from h2_bridge.dds_setup import init_dds
    from h2_bridge.robot_queries import RobotQueries

    err = Console(stderr=True)
    init_dds(args.interface, args.domain_id)  # DDSError -> one line, from cli()
    queries = RobotQueries(timeout_s=args.timeout)
    if args.watch:
        return _watch_fsm(queries, err)
    if args.map:
        return _map_fsm(queries, err, args.interface)

    with err.status(f"Asking on [bold]{args.interface}[/] (domain {args.domain_id})..."):
        answers = queries.ask_all()
    Console().print(discovery_tables.modes_table(answers, all_fsms=args.all))
    if not any(a.ok for a in answers):
        err.print("[bold red]No query was answered.[/] Check the interface and domain ID, and that the robot is on.")
        return 1
    return 0


def _fsm_names_or_none(queries, err):
    """The robot's {fsm id: name}, or None (with a message) if it didn't answer."""
    from h2_bridge.discovery.fsm_map import fsm_names

    with err.status("Reading the robot's FSM list..."):
        names = fsm_names(queries.ask("available_fsms"))
    if not names:
        err.print("[bold red]The robot didn't send its FSM list.[/] Check the interface and domain ID, "
                  "and that the robot is on (try --timeout 3).")
    return names or None


def _watch_fsm(queries, err):
    """--watch: one line per FSM change (and the first reading), until Ctrl-C; then what was seen."""
    import time

    from h2_bridge.discovery.fsm_map import read_fsm

    names = _fsm_names_or_none(queries, err)
    if names is None:
        return 1
    err.print("Watching the FSM state (asked once a second). Change modes with the remote; Ctrl-C to stop.")
    last = object()  # nothing matches it, so the first reading always prints
    seen = []
    try:
        while True:
            reading = read_fsm(queries, samples=1)
            key = (reading.fsm_id, reading.motion_mode)
            if key != last:
                last = key
                seen.append(reading.fsm_id)
                err.print(f"{time.strftime('%H:%M:%S')}  {discovery_tables.fsm_text(reading.fsm_id, names)}"
                          f"  [dim](motion switcher: {reading.motion_mode or '?'})[/]")
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    order = " -> ".join(discovery_tables.fsm_text(i, names, markup=False) for i in seen)
    err.print(f"\nStates seen, in order: {order or 'none'}")
    return 0


def _map_fsm(queries, err, interface):
    """--map: for each gear, ask the person to set it with the remote, then read the FSM id."""
    from rich.console import Console

    from h2_bridge.discovery.fsm_map import WALKTHROUGH, read_fsm, save_fsm_map

    names = _fsm_names_or_none(queries, err)
    if names is None:
        return 1
    err.print(f"Mapping {len(WALKTHROUGH)} modes. For each one: put the robot in it with the remote, wait until "
              "it has settled, then press Enter. Type s + Enter to skip one, Ctrl-C to stop.\n")
    steps = []
    try:
        for n, (gear, label) in enumerate(WALKTHROUGH, 1):
            answer = err.input(f"[bold]{n}/{len(WALKTHROUGH)}  {label}[/]: set it with the remote, then Enter ")
            if answer.strip().lower() == "s":
                steps.append((gear, label, None))
                err.print("   [dim]skipped[/]")
                continue
            while True:
                with err.status("   reading..."):
                    reading = read_fsm(queries)  # 3 readings over 1 s: catches a mode still switching
                err.print(f"   -> {discovery_tables.fsm_text(reading.fsm_id, names)}")
                if reading.stable:
                    break
                again = err.input(f"   [yellow]still changing {reading.seen}[/]: Enter to read again, "
                                  "k + Enter to keep the last one ")
                if again.strip().lower() == "k":
                    break
            steps.append((gear, label, reading))
    except (KeyboardInterrupt, EOFError):
        err.print("\n[dim]Stopped early.[/]")

    if not steps:
        return 0
    Console().print(discovery_tables.fsm_map_table(steps, names))
    path = save_fsm_map(steps, names, interface)
    err.print(f"[green]Saved to[/] {path}")
    return 0


def _cmd_show(args):
    """Handler for `h2-doctor discovery show`.

    Picks a saved snapshot (newest, or newest matching `name`), prints a
    one-line summary of the run, then --participants, --endpoints TOPIC, or the
    lists (all, or the ones picked with --topics / --services / --actions). --list lists the files instead.
    """
    from rich.console import Console

    from h2_bridge.discovery.interfaces import list_interfaces
    from h2_bridge.discovery.snapshot_files import load_snapshot
    from h2_bridge.discovery.snapshot_views import group_by_topic
    from h2_bridge.utils.output_paths import find_outputs

    out = Console()
    err = Console(stderr=True)

    files = find_outputs("discovery")  # newest first
    if not files:
        err.print("[bold red]No saved snapshots.[/] Save one with `discovery --save`.")
        return 1

    if args.list:
        out.print(discovery_tables.saved_table(files))
        return 0

    if args.name:
        # Match the <name> part, or the whole file name without ".json".
        matches = [f for f in files if args.name in (f.name, f.path.stem)]
        if not matches:
            names = ", ".join(sorted({f.name for f in files}))
            err.print(f"[bold red]No snapshot named {args.name!r}.[/] Saved names: {names}")
            return 1
        chosen = matches[0]  # newest with that name
    else:
        chosen = files[0]  # newest overall

    try:
        snapshot = load_snapshot(chosen.path)
    except ValueError as e:
        err.print(f"[bold red]{e}[/]")
        return 1

    out.print(
        f"[bold]{chosen.path.name}[/]  taken {snapshot.taken_at} on {snapshot.host}, "
        f"{snapshot.interface} (domain {snapshot.domain_id}), {snapshot.duration_s}s: "
        f"{len(snapshot.participants)} participants, {len(snapshot.endpoints)} endpoints"
    )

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
            err.print(f"[bold red]No topic {args.endpoints!r} in this snapshot.[/]{hint}")
            return 1
        out.print(discovery_tables.endpoints_table(dds_name, topics[dds_name], snapshot))
        return 0

    _print_interfaces(out, args, snapshot)
    return 0
