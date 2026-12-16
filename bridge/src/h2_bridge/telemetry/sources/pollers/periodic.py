"""PeriodicPoller: a thread that runs one round every `every_s` and hands out the result.

    poller = PeriodicPoller(FsmRound(queries), put, every_s=1.0).start()
    ...                                   # put(t, round.topic, data) after each round
    poller.stop()

Every poller uses this thread. The round says what to ask. It's any object with:

    topic        the topic name its messages go on, e.g. FSM_TOPIC
    ask()        do one round and return the message's data (plain, JSON-safe). If there's no
                 answer, return data that says so instead of raising.
    close()      optional: free what the round holds, e.g. a socket. Called after the last round.

A round can wait seconds for an answer, so each poller has its own thread instead of holding up the
poll loop.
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
        Time from the start of one round to the next. If a round takes longer, the next starts at
        once; missed rounds aren't made up.
    clock : callable
        Gives the messages their time. time.time, the same as the live source's DDS messages.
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
        """Stop the thread, waiting at most `timeout_s` for the current round. A longer round can't
        keep the program running. Safe to call twice."""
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
