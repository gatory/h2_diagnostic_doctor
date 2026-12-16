"""What `telemetry microphone` and `telemetry cameras` draw. Presentation only."""

from rich import box
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

# The bar's scale, not a limit: a quiet room is about -52 dBFS, speech about -35 to -22.
BAR_FROM_DBFS, BAR_TO_DBFS = -70.0, 0.0
BAR_WIDTH = 50


def microphone_panel(meter, now, listening, silent_after_s):
    """The live level from a MicMeter. `listening`: how many browsers are playing the sound."""
    silent_s = meter.silent_s(now)
    if silent_s > silent_after_s:
        body = (f"[yellow]Nothing for {silent_s:.0f} s.[/] Microphone off? "
                "Switch mode with L1 + L2 on the remote.")
    elif meter.level is None:
        body = "[dim]waiting for sound data...[/]"
    else:
        body = (f"{level_bar(meter.level)} {meter.level:4.0f} dBFS\n"
                f"[dim]loudest[/] {meter.loudest:.0f} dBFS   [dim]packets[/] {meter.packets} "
                f"({meter.packets_per_s(now):.1f}/s)   [dim]listening[/] {listening}")
    return Panel(body, title="Microphone", title_align="left", box=box.ROUNDED, expand=False)


def level_bar(level, width=BAR_WIDTH):
    """`width` characters, filled up to `level` (dBFS). `telemetry watch` draws it too."""
    filled = round((level - BAR_FROM_DBFS) / (BAR_TO_DBFS - BAR_FROM_DBFS) * width)
    filled = min(width, max(0, filled))
    return "█" * filled + "[dim]" + "·" * (width - filled) + "[/]"


def cameras_table(cameras):
    """One row per camera from the newest check (a parts_reader.cameras.Cameras)."""
    if not cameras.reachable:
        return f"[yellow]The camera relay doesn't answer:[/] {escape(cameras.error or '?')}"
    table = Table(title="Cameras", box=box.ROUNDED, header_style="bold cyan")
    table.add_column("Camera", style="bold")
    table.add_column("Which")
    table.add_column("State")
    table.add_column("Pictures/s", justify="right")
    table.add_column("Size", justify="right")
    table.add_column("Note", style="dim")
    for c in cameras.cameras:
        state = "[red]no picture[/]" if not c.ok else "[red]frozen[/]" if c.frozen else "[green]ok[/]"
        wanted = f" / {c.requested_fps:g}" if c.requested_fps else ""
        table.add_row(c.name, c.label, state, f"{c.fps:.1f}{wanted}" if c.ok and c.fps is not None else "-",
                      f"{c.width}x{c.height}" if c.ok and c.width else "-", escape(c.error or ""))
    return table
