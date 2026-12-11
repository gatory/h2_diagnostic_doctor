"""`h2-doctor modes ...` commands: which mode (FSM state) the robot is in, read while a person changes it.

    h2-doctor modes watch            # print the FSM state each time it changes, until Ctrl-C
    h2-doctor modes map              # step through the five gears with the remote; save which FSM id each is
    h2-doctor modes --timeout 3 map  # wait longer for each answer

Only reads (the allowlisted getters in robot_queries.py): change modes with the remote as usual,
on the gantry. Every getter asked once, with its answer: `h2-doctor discovery --getters`.
The logic is in h2_bridge/fsm_map.py, the tables in modes_tables.py; maps are saved to outputs/modes/.
"""

import argparse

from h2_bridge.cli import modes_tables

_MODES_EXAMPLES = """\
examples:
  h2-doctor modes watch            print the FSM state each time it changes, until Ctrl-C
  h2-doctor modes map              step through Zero torque, Damp, Ready, Walk 1, Walk 2:
                                   put the robot in each with the remote, press Enter,
                                   and get (and save, in outputs/modes/) which FSM id each one is
  h2-doctor modes --timeout 3 map  wait longer for slow answers

Both only read: change modes with the remote as usual (on the gantry). "service not running"
means nothing answers the loco getters, e.g. in development mode (Unitree's walking controller off).
To ask every getter once: h2-doctor discovery --getters.
"""


def register(commands):
    """Add the `modes` group to the root parser's subcommands."""
    modes = commands.add_parser(
        "modes",
        help="Watch which mode (FSM state) the robot is in, or map each gear to its FSM id (query-only)",
        description="Read the robot's FSM state (query-only getters) while you change modes with the remote. "
                    "Needs the robot's network (see the global --iface / --domain).",
        epilog=_MODES_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    modes.add_argument(
        "--timeout", type=float, default=1.0, metavar="SECS",
        help="how long to wait for each answer (default: %(default)s)",
    )
    jobs = modes.add_subparsers(dest="modes_command", metavar="<command>", required=True)
    jobs.add_parser(
        "watch", help="print the FSM state each time it changes (asked once a second), until Ctrl-C",
    ).set_defaults(func=_cmd_watch)
    jobs.add_parser(
        "map", help="guided: put the robot in each gear (Zero torque, Damp, Ready, Walk 1, Walk 2) with the "
                    "remote, press Enter, and get which FSM id it is; saved to outputs/modes/",
    ).set_defaults(func=_cmd_map)


def _queries(args):
    """Start DDS and make the getters' clients (DDSError -> one line, from cli())."""
    from h2_bridge.dds_setup import init_dds
    from h2_bridge.robot_queries import RobotQueries

    init_dds(args.interface, args.domain_id)
    return RobotQueries(timeout_s=args.timeout)


def _cmd_watch(args):
    """Handler for `h2-doctor modes watch`. Returns 1 if the FSM list can't be read."""
    from rich.console import Console

    return _watch_fsm(_queries(args), Console(stderr=True))


def _cmd_map(args):
    """Handler for `h2-doctor modes map`. Returns 1 if the FSM list can't be read."""
    from rich.console import Console

    return _map_fsm(_queries(args), Console(stderr=True), args.interface)


def _fsm_names_or_none(queries, err):
    """The robot's {fsm id: name}, or None (with a message) if it didn't answer."""
    from h2_bridge.robot_queries import fsm_names

    with err.status("Reading the robot's FSM list..."):
        names = fsm_names(queries.ask("available_fsms"))
    if not names:
        err.print("[bold red]The robot didn't send its FSM list.[/] Check the interface and domain ID, "
                  "and that the robot is on (try `modes --timeout 3 ...`).")
    return names or None


def _watch_fsm(queries, err):
    """`modes watch`: one line per FSM change (and the first reading), until Ctrl-C; then what was seen."""
    import time

    from h2_bridge.fsm_map import read_fsm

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
                err.print(f"{time.strftime('%H:%M:%S')}  {modes_tables.fsm_text(reading.fsm_id, names)}"
                          f"  [dim](motion switcher: {reading.motion_mode or '?'})[/]")
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    order = " -> ".join(modes_tables.fsm_text(i, names, markup=False) for i in seen)
    err.print(f"\nStates seen, in order: {order or 'none'}")
    return 0


def _map_fsm(queries, err, interface):
    """`modes map`: for each gear, ask the person to set it with the remote, then read the FSM id."""
    from rich.console import Console

    from h2_bridge.fsm_map import WALKTHROUGH, read_fsm, save_fsm_map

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
                err.print(f"   -> {modes_tables.fsm_text(reading.fsm_id, names)}")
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
    Console().print(modes_tables.fsm_map_table(steps, names))
    path = save_fsm_map(steps, names, interface)
    err.print(f"[green]Saved to[/] {path}")
    return 0
