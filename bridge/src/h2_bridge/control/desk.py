"""CommandDesk: puts the layers together. A browser's text goes parse -> auth -> service.

    desk = CommandDesk(key, live=True, robot=RobotCommands(), queries=RobotQueries(services=("voice",)),
                       log=CommandLog("eth10")).start()
    server = WebSocketServer(host, port, on_message=desk.submit)
    desk.state()          # the "controls" part of each snapshot message (server/messages.py)
    desk.stop()

Names: robot_commands.COMMANDS (set_volume, set_led). Anything a browser sends that isn't a
command message is ignored. Every command, refused ones too, is replied to (to the browser
that sent it) and logged, never with its key: _finish() is the one place both happen.
"""

import time

from h2_bridge.control.auth import KeyCheck
from h2_bridge.control.requests import Reply, parse_command
from h2_bridge.control.service import CommandService

REPLAY_OFF = "a replay: there's no robot to command"


class CommandDesk:
    """The dashboard's commands: checked, queued, run one at a time, replied to and logged.

    Parameters
    ----------
    key : str | None
        The command key (command_key.load_key()); None: every command is refused.
    live : bool
        False on a replay: no robot, so every command is refused and nothing is polled.
    robot : RobotCommands | None
        The gateway; None if it couldn't be made (`robot_error` says why).
    queries : RobotQueries | None
        For the volume (needs the "voice" service); None: the volume isn't shown.
    log : callable | None
        log(entry): one dict per command (t, who, id, name, args, status, code, error, seconds); log.CommandLog.
    """

    def __init__(self, key, live, robot=None, queries=None, log=None, robot_error=None, clock=time.time):
        self._live = live
        self._auth = KeyCheck(key)
        self._log = log or (lambda entry: None)
        self._clock = clock
        self._service = CommandService(robot, queries, self._finish, robot_error=robot_error, clock=clock)

    @property
    def enabled(self):
        return self.off_reason is None

    @property
    def off_reason(self):
        """Why commands are refused, in words; None when they're accepted (with the key)."""
        return REPLAY_OFF if not self._live else self._auth.off_reason

    # ------------------------------------------------------------ Lifetime (main thread)

    def start(self):
        if self._live:
            self._service.start()
        return self

    def stop(self, timeout_s=3.0):
        """Stop the service's thread after the call it's in (queued commands are dropped). Safe to call twice."""
        self._service.stop(timeout_s)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc_info):
        self.stop()

    # ------------------------------------------------------------ The server's thread

    def submit(self, text, reply, who):
        """The transport: one message from browser `who`. A command goes on to take(); anything else is
        ignored. reply(text) answers that browser only. Never blocks."""
        request = parse_command(text, who)
        if request is not None:
            self.take(request, reply)

    def take(self, request, reply):
        """One Request: refused at once (off, or auth says no), or handed to the service."""
        if not self._live:
            return self._finish(request, reply, "refused", f"commands are off: {REPLAY_OFF}")
        refusal = self._auth.refusal(request)
        if refusal:
            return self._finish(request, reply, "refused", refusal)
        self._service.take(request, reply)

    # ------------------------------------------------------------ Any thread

    def state(self):
        """The "controls" part of the snapshot message (server/messages.py): plain data, JSON-safe."""
        return {"enabled": self.enabled, "off_reason": self.off_reason, **self._service.state()}

    # ------------------------------------------------------------ Both threads

    def _finish(self, request, reply, status, error="", code=None, seconds=None, args=None):
        """Reply to the browser that asked, and log it (args: the checked ones; None if refused before)."""
        reply(Reply(request.id, request.name, status, error, code, seconds).to_json())
        self._log({
            "t": self._clock(), "who": request.who, "id": request.id, "name": request.name, "args": args,
            "status": status, "code": code, "error": error, "seconds": seconds,
        })
