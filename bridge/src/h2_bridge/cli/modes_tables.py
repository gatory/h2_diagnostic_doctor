"""Rich output for `h2-doctor modes ...` (cli/modes_commands.py). Presentation only.

    fsm_text(fsm_id, names)       "601 HybridWalk", for the watch and map lines
    fsm_map_table(steps, names)   one row per mode stepped through (modes map)
"""


def fsm_text(fsm_id, names, markup=True):
    """"601 HybridWalk" (bold), or "no answer" when the robot didn't say."""
    from rich.markup import escape

    if fsm_id is None:
        return "[red]no answer[/]" if markup else "no answer"
    name = names.get(fsm_id, "?")
    return f"[bold]{fsm_id}[/] {escape(str(name))}" if markup else f"{fsm_id} {name}"


def fsm_map_table(steps, names):
    """One row per mode stepped through in --map: the mode, its FSM id and name, and whether it was settled."""
    from rich.table import Table

    table = Table(title="FSM map (from the remote)", header_style="bold cyan")
    table.add_column("Mode", style="bold")
    table.add_column("FSM id", justify="right")
    table.add_column("FSM name", style="magenta")
    table.add_column("Readings", style="dim")

    for _, label, reading in steps:
        if reading is None:
            table.add_row(label, "-", "[dim]skipped[/]", "")
            continue
        fsm_id = "?" if reading.fsm_id is None else str(reading.fsm_id)
        readings = ", ".join("-" if r is None else str(r) for r in reading.seen)
        if not reading.stable:
            readings = f"[yellow]{readings} (changing)[/]"
        table.add_row(label, fsm_id, str(names.get(reading.fsm_id, "?")), readings)
    return table
