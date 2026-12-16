"""Pollers: what the live source asks or measures on a timer, besides its DDS topics.

    periodic.py      PeriodicPoller: the thread every poller runs in
    fsm.py           the robot's FSM state, every second
    cameras.py       how the cameras are, from the camera relay, every 5 s
    microphone.py    how loud the microphone is, twice a second
    live_pollers.py  which of them a live source runs

Each sends its answers as messages on its own topic name (telemetry/constants.py), so the snapshot,
recordings and replays treat them like any other message.

To add one: write a module with a round (see periodic.py) and add it to live_pollers().
"""
