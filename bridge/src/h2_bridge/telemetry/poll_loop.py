"""The one poll loop: poll a source and hand every batch to each consumer.

    run(source, [builder, recorder, dashboard], duration=10)

A consumer is any object with

    add(messages, now)    called once per poll: the new messages, oldest first (may be empty),
                          and the source's clock

Consumers are called in the order given. Put one that others read first: checkup reads the
snapshot builder, so the builder comes before it.

`telemetry watch`, `telemetry replay`, `checkup` and `server` all use this loop, each with its own
source and consumers.

Ctrl-C stops the loop after the current poll, so a recording never ends in the middle of a line.
A second Ctrl-C stops at once.
"""

import signal
import time
from typing import Protocol, runtime_checkable

from h2_bridge.telemetry.constants import POLL_SECS


@runtime_checkable
class Consumer(Protocol):
    """Anything run() can hand batches to. A class fits by having add(); it doesn't inherit this.

    isinstance(x, Consumer) only checks that `add` exists, not its arguments.
    """

    def add(self, messages, now):
        """Take one poll's messages (oldest first, may be empty) and the source's clock."""
        ...


def check_consumers(consumers):
    """Return `consumers` as a list, or raise TypeError if it isn't a list of Consumers."""
    if isinstance(consumers, Consumer):
        raise TypeError(f"consumers must be a list, not a single {type(consumers).__name__}")
    consumers = list(consumers)  # a generator would be used up by the check below
    for i, consumer in enumerate(consumers):
        if not isinstance(consumer, Consumer) or not callable(consumer.add):
            raise TypeError(f"consumer {i} ({type(consumer).__name__}) has no add(messages, now) method")
    return consumers


def run(source, consumers, duration=None, poll_secs=POLL_SECS):
    """Poll `source` until `duration` seconds pass on its clock (None: forever), Ctrl-C, or it's done.

    `duration` is in the source's time, so for a replay it means the first N seconds of the recording.

    `poll_secs` is the time from the start of one poll to the next (0: don't wait). The consumers'
    work counts as part of it; if that takes longer, the next poll starts at once.

    Returns True if stopped by Ctrl-C. Raises TypeError before starting the source if `consumers`
    isn't a list of Consumers.
    """
    consumers = check_consumers(consumers)
    stop = False

    def on_ctrl_c(signum, frame):
        nonlocal stop
        if stop:  # second Ctrl-C: give up waiting
            raise KeyboardInterrupt
        stop = True

    source.start()  # no-op if already started; makes now() meaningful for the deadline
    end = None if duration is None else source.now() + duration
    previous = signal.signal(signal.SIGINT, on_ctrl_c)
    next_poll = time.monotonic() + poll_secs
    try:
        while not stop and not source.done:
            if poll_secs:
                time.sleep(max(0.0, next_poll - time.monotonic()))
                next_poll = max(next_poll + poll_secs, time.monotonic())  # never bank up missed polls
            messages = source.poll()
            now = source.now()
            for consumer in consumers:
                consumer.add(messages, now)
            if end is not None and now >= end:
                break
    finally:
        signal.signal(signal.SIGINT, previous)
    return stop
