"""CommandDesk: takes the dashboard's commands, checks them, and runs them one at a time in its own thread.

    desk = CommandDesk(key, live=True, robot=RobotCommands(), queries=RobotQueries(services=("voice",)),
                       log=print).start()
    server = WebSocketServer(host, port, on_message=desk.submit)
    desk.state()          # the "controls" part of each snapshot message (messages.py)
    desk.stop()

A browser sends (one JSON text message):

    {"type": "command", "id": "c12", "key": "<H2_COMMAND_KEY>", "name": "set_volume", "args": {"volume": 60}}

and gets one reply, to it alone (never broadcast):

    {"type": "reply", "protocol": 1, "id": "c12", "name": "set_volume",
     "status": "done" | "failed" | "refused", "error": "", "code": 0 | null, "seconds": 0.04}

  refused  never reached the robot: commands off (no key / a replay), wrong key, unknown name,
           bad args, or too many waiting (MAX_WAITING)
  failed   the robot answered with an RPC error (`code`, robot_queries.ERROR_NAMES)
  done     the robot accepted it (code 0)

Names: robot_commands.COMMANDS (set_volume, set_led). Anything else a browser sends is ignored.

Threads: submit() runs on the server's thread, so it only checks and queues (never the RPC call:
that can wait up to its timeout and would stall every browser's snapshots). This desk's own
thread makes the calls, one at a time, and in between asks the volume (a getter on the
allowlist, every VOLUME_POLL_S), for state().
Every command, refused ones too, goes to `log` (never the key).
"""

import json
import queue
import threading
import time

from h2_bridge.robot_commands import COMMANDS, CommandError, check
from h2_bridge.robot_queries import ERROR_NAMES, volume_of
from h2_bridge.server.command_key import KEY_VARIABLE, key_matches
from h2_bridge.server.messages import PROTOCOL

MAX_WAITING = 4  # commands queued at once; more are refused as busy (a slider sends on release, not per pixel)
MAX_ID = 64  # characters in a command's id
VOLUME_POLL_S = 2.0


class CommandDesk:
    """Checks, queues, runs and logs the dashboard's commands; keeps what the Features tab shows.

    Parameters
    ----------
    key : str | None
        The command key (command_key.load_key()); None: every command is refused.
    live : bool
        False on a replay: no robot, so every command is refused and nothing is polled.
    robot : RobotCommands | None
        Runs the robot commands; None if it couldn't be made (`robot_error` says why).
    queries : RobotQueries | None
        For the volume (needs the "voice" service); None: the volume isn't shown.
    log : callable | None
        log(entry): one dict per command (time, who, id, name, args, status, code, error, seconds).
    """

    def __init__(self, key, live, robot=None, queries=None, log=None, robot_error=None,
                 clock=time.time):
        self._key = key
        self._live = live
        self._robot = robot
        self._robot_error = robot_error or "the voice service client couldn't be made"
        self._queries = queries
        self._log = log or (lambda entry: None)
        self._clock = clock
        self._jobs = queue.Queue(maxsize=MAX_WAITING)
        self._lock = threading.Lock()  # guards the fields below (this thread writes, publisher reads)
        self._running = 0
        self._volume = None  # last good volume (0-100)
        self._volume_code = None  # the last attempt's code
        self._volume_t = None  # clock() of the last good answer
        self._led = None  # [r, g, b] last set through here (the robot can't be asked)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="command-desk", daemon=True)

    @property
    def enabled(self):
        return self._live and self._key is not None

    @property
    def off_reason(self):
        """Why commands are refused, in words; None when they're accepted (with the key)."""
        if not self._live:
            return "a replay: there's no robot to command"
        if self._key is None:
            return f"no {KEY_VARIABLE} set on the bridge (bridge/.env)"
        return None

    # ------------------------------------------------------------ Lifetime (main thread)

    def start(self):
        if self._live and not self._thread.is_alive():
            self._thread.start()
        return self

    def stop(self, timeout_s=3.0):
        """Stop the thread after the call it's in (queued commands are dropped). Safe to call twice."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout_s)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc_info):
        self.stop()

    # ------------------------------------------------------------ The server's thread

    def submit(self, text, reply, who):
        """One message from browser `who`: a command is checked and queued, or refused at once
        with reply(text). Anything that isn't a command is ignored. Never blocks."""
        try:
            message = json.loads(text)
        except ValueError:
            return
        if not isinstance(message, dict) or message.get("type") != "command":
            return
        cid = message.get("id")
        cid = cid if isinstance(cid, str) and len(cid) <= MAX_ID else None
        name = message.get("name")
        name = name if isinstance(name, str) and name in COMMANDS else str(name)[:MAX_ID]
        job = _Job(cid, name, None, who, reply)

        if self.off_reason:
            return self._finish(job, "refused", f"commands are off: {self.off_reason}")
        if not key_matches(message.get("key"), self._key):
            return self._finish(job, "refused", "wrong command key (set it in the dashboard's Settings)")
        try:
            args = message.get("args", {})
            job.args = check(name, args)
        except CommandError as e:
            return self._finish(job, "refused", str(e))
        if self._robot is None:
            return self._finish(job, "refused", self._robot_error)
        try:
            self._jobs.put_nowait(job)
        except queue.Full:
            return self._finish(job, "refused", f"busy: {MAX_WAITING} commands are already waiting")

    # ------------------------------------------------------------ Any thread

    def state(self):
        """The "controls" part of the snapshot message (messages.py): plain data, JSON-safe."""
        with self._lock:
            volume = None
            if self._volume_code is not None:
                volume = {
                    "value": self._volume,
                    "code": self._volume_code,
                    "age_s": None if self._volume_t is None else max(0.0, self._clock() - self._volume_t),
                }
            return {
                "enabled": self.enabled,
                "off_reason": self.off_reason,
                "busy": self._jobs.qsize() + self._running,
                "volume": volume,
                "led": None if self._led is None else list(self._led),
            }

    # ------------------------------------------------------------ This desk's thread

    def _run(self):
        due = {"volume": 0.0}  # time.monotonic() each poll is next due
        while not self._stop.is_set():
            wait = max(0.0, min(min(due.values()) - time.monotonic(), 0.5))
            try:
                job = self._jobs.get(timeout=wait)
            except queue.Empty:
                job = None
            if job is not None and not self._stop.is_set():
                with self._lock:
                    self._running = 1
                try:
                    self._do(job, due)
                finally:
                    with self._lock:
                        self._running = 0
            now = time.monotonic()
            if self._queries is not None and now >= due["volume"]:
                due["volume"] = now + VOLUME_POLL_S
                self._poll_volume()

    def _do(self, job, due):
        """Run one queued command and reply."""
        try:
            answer = self._robot.run(job.name, job.args)
        except CommandError as e:  # check() passed in submit(), so this shouldn't happen
            return self._finish(job, "refused", str(e))
        if answer.ok:
            if job.name == "set_led":
                with self._lock:
                    self._led = [job.args["r"], job.args["g"], job.args["b"]]
            if job.name == "set_volume":
                due["volume"] = 0.0  # ask the robot right after: the slider shows what it really has
            self._finish(job, "done", code=0, seconds=answer.seconds)
        else:
            error = ERROR_NAMES.get(answer.code, f"error {answer.code}")
            self._finish(job, "failed", error, code=answer.code, seconds=answer.seconds)

    def _poll_volume(self):
        answer = self._queries.ask("volume")
        volume = volume_of(answer)
        with self._lock:
            self._volume_code = answer.code if volume is not None or not answer.ok else 3106
            if volume is not None:
                self._volume = volume
                self._volume_t = self._clock()

    # ------------------------------------------------------------ Both threads

    def _finish(self, job, status, error="", code=None, seconds=None):
        """Reply to the browser that asked, and log it."""
        reply = {
            "type": "reply", "protocol": PROTOCOL, "id": job.id, "name": job.name,
            "status": status, "error": error, "code": code, "seconds": seconds,
        }
        job.reply(json.dumps(reply))
        self._log({
            "t": self._clock(), "who": job.who, "id": job.id, "name": job.name, "args": job.args,
            "status": status, "code": code, "error": error, "seconds": seconds,
        })


class _Job:
    __slots__ = ("id", "name", "args", "who", "reply")

    def __init__(self, cid, name, args, who, reply):
        self.id, self.name, self.args, self.who, self.reply = cid, name, args, who, reply
