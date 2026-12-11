"""CommandService: the rules for a command that passed auth, the queue, and the thread that runs them.

    service = CommandService(robot, queries, finish=desk_finish).start()
    service.take(request, reply)     # checks the args and queues it, or finishes it as refused
    service.state()                  # busy, volume, led: part of the Features tab's controls
    service.stop()

Threads: take() runs on the server's thread, so it only checks and queues (never the RPC call:
that can wait up to its timeout and would stall every browser's snapshots). The service's own
thread makes the calls, one at a time, and in between asks the volume (a getter on the
allowlist, every VOLUME_POLL_S).

Every outcome goes to finish(request, reply, status, ...), which replies and logs (desk.py):
the service decides, it never writes to a browser or a file itself.
"""

import queue
import threading
import time

from h2_bridge.robot_commands import CommandError, check
from h2_bridge.robot_queries import ERROR_NAMES, volume_of

MAX_WAITING = 4  # commands queued at once; more are refused as busy (a slider sends on release, not per pixel)
VOLUME_POLL_S = 2.0


class CommandService:
    """Checks, queues and runs commands through the gateway; keeps what the Features tab shows.

    Parameters
    ----------
    robot : RobotCommands | None
        The gateway (robot_commands.py, or a fake with the same run()); None: every command is refused.
    queries : RobotQueries | None
        For the volume (needs the "voice" service); None: the volume isn't shown.
    finish : callable
        finish(request, reply, status, error="", code=None, seconds=None, args=None): the outcome.
    robot_error : str | None
        Why `robot` is None, for the refusals.
    """

    def __init__(self, robot, queries, finish, robot_error=None, clock=time.time):
        self._robot = robot
        self._robot_error = robot_error or "the voice service client couldn't be made"
        self._queries = queries
        self._finish = finish
        self._clock = clock
        self._jobs = queue.Queue(maxsize=MAX_WAITING)
        self._lock = threading.Lock()  # guards the fields below (this thread writes, the publisher reads)
        self._running = 0
        self._volume = None  # last good volume (0-100)
        self._volume_code = None  # the last attempt's code
        self._volume_t = None  # clock() of the last good answer
        self._led = None  # [r, g, b] last set through here (the robot can't be asked)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="command-desk", daemon=True)

    # ------------------------------------------------------------ Lifetime (main thread)

    def start(self):
        if not self._thread.is_alive():
            self._thread.start()
        return self

    def stop(self, timeout_s=3.0):
        """Stop the thread after the call it's in (queued commands are dropped). Safe to call twice."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout_s)

    # ------------------------------------------------------------ The server's thread

    def take(self, request, reply):
        """A request auth let through: check its args and queue it, or finish it as refused. Never blocks."""
        try:
            args = check(request.name, request.args)
        except CommandError as e:
            return self._finish(request, reply, "refused", str(e))
        if self._robot is None:
            return self._finish(request, reply, "refused", self._robot_error, args=args)
        try:
            self._jobs.put_nowait(_Job(request, args, reply))
        except queue.Full:
            return self._finish(request, reply, "refused", f"busy: {MAX_WAITING} commands are already waiting",
                                args=args)

    # ------------------------------------------------------------ Any thread

    def state(self):
        """busy, volume and led: plain data, JSON-safe (the rest of "controls" is the desk's)."""
        with self._lock:
            volume = None
            if self._volume_code is not None:
                volume = {
                    "value": self._volume,
                    "code": self._volume_code,
                    "age_s": None if self._volume_t is None else max(0.0, self._clock() - self._volume_t),
                }
            return {
                "busy": self._jobs.qsize() + self._running,
                "volume": volume,
                "led": None if self._led is None else list(self._led),
            }

    # ------------------------------------------------------------ This service's thread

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
        """Run one queued command through the gateway, and finish it."""
        name, args = job.request.name, job.args
        try:
            answer = self._robot.run(name, args)
        except CommandError as e:  # take() already checked, so this shouldn't happen
            return self._finish(job.request, job.reply, "refused", str(e), args=args)
        if answer.ok:
            if name == "set_led":
                with self._lock:
                    self._led = [args["r"], args["g"], args["b"]]
            if name == "set_volume":
                due["volume"] = 0.0  # ask the robot right after: the slider shows what it really has
            self._finish(job.request, job.reply, "done", code=0, seconds=answer.seconds, args=args)
        else:
            error = ERROR_NAMES.get(answer.code, f"error {answer.code}")
            self._finish(job.request, job.reply, "failed", error, code=answer.code, seconds=answer.seconds,
                         args=args)

    def _poll_volume(self):
        answer = self._queries.ask("volume")
        volume = volume_of(answer)
        with self._lock:
            self._volume_code = answer.code if volume is not None or not answer.ok else 3106
            if volume is not None:
                self._volume = volume
                self._volume_t = self._clock()


class _Job:
    """A queued command: the request, its checked args, and where its reply goes."""

    __slots__ = ("request", "args", "reply")

    def __init__(self, request, args, reply):
        self.request, self.args, self.reply = request, args, reply
