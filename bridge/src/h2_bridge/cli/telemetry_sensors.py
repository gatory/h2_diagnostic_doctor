"""`h2-doctor telemetry microphone` and `telemetry cameras`: test one sensor on its own, live.

    h2-doctor telemetry microphone            # a level bar, and a link to listen
    h2-doctor telemetry cameras               # each camera's numbers, and a link to look

These commands don't use DDS and save nothing. The microphone is a multicast stream, measured and played
by telemetry/microphone/. The camera relay (bridge/camera_relay/) checks the cameras and serves the pictures.
"""

import argparse
import contextlib
import time

from h2_bridge.cli.common import positive
from h2_bridge.constants import RELAY_URL

LISTEN_HOST, LISTEN_PORT = "127.0.0.1", 8091  # this computer only: the page has no login
MIC_REDRAW_S = 0.1
MIC_SILENT_S = 2.0  # then say it may be off
CAMERA_CHECK_PAUSE_S = 1.0  # keep below the relay's LINGER_S (3 s), so the cameras stay open

_MICROPHONE_EXAMPLES = f"""\
examples:
  h2-doctor telemetry microphone           until Ctrl-C; talk to the robot and the bar should move
  h2-doctor telemetry microphone -t 5      5 s; exit code 0 if any sound data came, 1 if none

To listen, open the link it prints. The page has no login, so only this computer can open it. If the
command runs on the robot, bring the page to your computer first, then open the link there:
  ssh -L {LISTEN_PORT}:localhost:{LISTEN_PORT} <user>@<robot>

Nothing is recorded. In close interaction mode the robot sends no sound: L1 + L2 on the remote switches.
"""

_CAMERAS_EXAMPLES = """\
examples:
  h2-doctor telemetry cameras              check all cameras again and again, until Ctrl-C
  h2-doctor telemetry cameras -t 1         check once; exit code 0 if every camera sends moving pictures, else 1

To see the pictures, open the link it prints. If the command runs on the robot, bring it to your computer first:
  ssh -L 8090:localhost:8090 <user>@<robot>

Needs the camera relay (it starts with the robot's computer). To try it anywhere:
  uv run python camera_relay/relay.py --fake
"""


def register(telemetry_cmds):
    """Add `microphone` and `cameras` to the `telemetry` group."""
    microphone = telemetry_cmds.add_parser(
        "microphone",
        help="Test the microphone: live level, and a link to listen",
        description="Show how loud the robot's microphone is, live, and serve a page to listen to it. "
                    "Needs the robot's network (see the global --iface). Read-only; records nothing.",
        epilog=_MICROPHONE_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_duration(microphone)
    microphone.add_argument(
        "--port", type=int, default=LISTEN_PORT, help="port of the page to listen on (default: %(default)s)",
    )
    microphone.set_defaults(func=_cmd_microphone)

    cameras = telemetry_cmds.add_parser(
        "cameras",
        help="Test the cameras: live frame rate and state, and a link to look",
        description="Have the camera relay check every camera again and again, and show what it measured.",
        epilog=_CAMERAS_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_duration(cameras)
    cameras.add_argument(
        "--relay", default=RELAY_URL, metavar="URL", help="the camera relay's address (default: %(default)s)",
    )
    cameras.set_defaults(func=_cmd_cameras)


def _add_duration(parser):
    parser.add_argument(
        "-t", "--duration", type=positive, default=None, metavar="SECS",
        help="stop after SECS seconds (default: run until Ctrl-C)",
    )


@contextlib.contextmanager
def _live(first=""):
    """A rich Live on stdout, redrawn only by update(refresh=True). Piped, it prints the last screen and a line end."""
    from rich.console import Console
    from rich.live import Live

    console = Console()
    with Live(first, console=console, auto_refresh=False) as live:
        yield live
    if not console.is_terminal:
        console.print()


def _cmd_microphone(args):
    """Handler for `h2-doctor telemetry microphone [-t SECS] [--port N]`. Returns 1 if no sound data came."""
    from rich.console import Console

    from h2_bridge.robot.sensors import MIC_GROUP, MIC_PORT
    from h2_bridge.telemetry.microphone.listen_page import ListenPage
    from h2_bridge.telemetry.microphone.sound_level import MicMeter
    from h2_bridge.utils.multicast import interface_ip, join_multicast

    err = Console(stderr=True)
    try:
        sock = join_multicast(MIC_GROUP, MIC_PORT, interface_ip(args.interface))
    except OSError as e:
        err.print(f"[bold red]Can't listen:[/] {e}")
        return 1
    with sock:
        try:
            page = ListenPage(LISTEN_HOST, args.port)
        except OSError as e:
            err.print(f"[bold red]Can't serve the page on port {args.port}:[/] {e.strerror or e}. Try another --port.")
            return 1
        meter = MicMeter()
        with page, contextlib.suppress(KeyboardInterrupt):
            err.print(f"To listen, open [bold]{page.url}[/]  (Ctrl-C stops)")
            _watch_microphone(sock, meter, page, args.duration)

    if not meter.packets:
        err.print("[bold red]No sound data came.[/] Microphone off? Switch mode with L1 + L2 on the remote.")
        return 1
    err.print(f"{meter.packets} packets, loudest {meter.loudest:.0f} dBFS.")
    return 0


def _watch_microphone(sock, meter, page, duration):
    """Receive, measure, pass on and draw, until `duration` seconds pass (None: forever)."""
    from h2_bridge.cli.telemetry_sensors_tables import microphone_panel
    from h2_bridge.utils.multicast import receive

    started = redraw_at = time.monotonic()
    meter.start(started)
    with _live() as live:
        while duration is None or time.monotonic() - started < duration:
            packet = receive(sock, MIC_REDRAW_S)
            now = time.monotonic()
            if packet:
                meter.add(packet, now)
                page.send(packet)
            if now >= redraw_at:
                live.update(microphone_panel(meter, now, page.listening, MIC_SILENT_S), refresh=True)
                redraw_at = now + MIC_REDRAW_S


def _cmd_cameras(args):
    """Handler for `h2-doctor telemetry cameras [-t SECS] [--relay URL]`.
    Returns 1 unless, in the last check, every camera sent moving pictures."""
    from rich.console import Console

    from h2_bridge.telemetry.sources.pollers.cameras import CameraRound

    err = Console(stderr=True)
    err.print(f"To see the pictures, open [bold]{args.relay.rstrip('/')}/[/]  (Ctrl-C stops)")
    cameras = None
    with contextlib.suppress(KeyboardInterrupt):
        for cameras in _check_cameras(CameraRound(args.relay, always_check=True), args.duration):
            pass
    if cameras is None:
        err.print("[yellow]Stopped[/] before the first check was done.")
        return 1
    if not cameras.reachable:
        err.print("Start the camera relay, or give its address with --relay.")
        return 1
    return 0 if cameras.cameras and all(c.ok and not c.frozen for c in cameras.cameras) else 1


def _check_cameras(camera_round, duration):
    """Check the cameras and draw the result, again and again; yields each result (parts_reader.cameras.Cameras).
    Always at least one check; none starts after `duration` seconds (None: forever)."""
    from h2_bridge.cli.telemetry_sensors_tables import cameras_table
    from h2_bridge.parts_reader.cameras import read_cameras

    started = time.monotonic()
    with _live("Checking the cameras...") as live:
        while True:
            cameras = read_cameras(camera_round.ask(), now=time.time(), age_s=0.0)
            live.update(cameras_table(cameras), refresh=True)
            yield cameras
            if duration is not None and time.monotonic() - started >= duration:
                return
            time.sleep(CAMERA_CHECK_PAUSE_S)
