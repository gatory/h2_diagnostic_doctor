"""PeriodicPoller: one thread that runs a round every `every_s` and hands out what it found.

    poller = PeriodicPoller(FsmRound(queries), put=source_inbox_put, every_s=1.0).start()
    ...                                   # put(t, round.topic, data) once per round
    poller.stop()

The thread is the same for every poller; what is asked is the round's job. A round is any
object with (no base class, like poll_loop's Consumer):

    topic        the pseudo-topic its messages go on, e.g. FSM_TOPIC
    ask()        one round: ask whatever it asks, return the message's data (plain, JSON-safe).
                 Never raises for an unanswered question: "no answer" is data too, so the
                 snapshot can tell it from a stopped poller (no new message, its age grows).
                 Anything to remember between rounds (a first question to repeat until it's
                 answered, names learned once) lives in the round.
    close()      optional: free what the round holds (a socket); called once, after its last round

Each poller has its own thread because one round can wait up to its timeout for an answer:
in the poll loop that would stall every poll.
"""

import threading
import time


class PeriodicPoller:
    """A daemon thread that calls put(t, round.topic, round.ask()) once per `every_s`.

    Parameters
    ----------
    round : object with `topic` and `ask()`
        What one round asks (see the module docstring).
    put : callable
        put(t, topic, data): hands one message over. Called from this thread, so it must be thread-safe.
    every_s : float
        Time from the start of one round to the next. A round that takes longer starts the next at once:
        missed rounds are never banked up.
    clock : callable
        The message timestamps; time.time, like the live source's DDS messages.
    name : str
        The thread's name (shows in debuggers and thread dumps).
    """

    def __init__(self, round, put, every_s, clock=time.time, name="poller"):
        self.round = round
        self._put = put
        self._every_s = every_s
        self._clock = clock
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self, timeout_s=2.0):
        """Ask the thread to stop and wait for it, at most `timeout_s` (a round in progress may take
        longer: the thread is a daemon, so it never keeps the program alive). Safe to call twice."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout_s)

    def ask_once(self):
        """One round, handed out as one message. The thread calls it; tests can too, without a thread."""
        data = self.round.ask()
        self._put(self._clock(), self.round.topic, data)

    def _run(self):
        next_at = time.monotonic()
        while not self._stop.is_set():
            self.ask_once()
            next_at += self._every_s
            next_at = max(next_at, time.monotonic())  # never bank up missed rounds
            self._stop.wait(next_at - time.monotonic())
        if hasattr(self.round, "close"):
            self.round.close()
