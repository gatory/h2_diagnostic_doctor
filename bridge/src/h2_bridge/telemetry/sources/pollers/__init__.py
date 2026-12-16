"""Pollers: what the live source asks or measures on a timer, besides its DDS topics.

    periodic.py     PeriodicPoller: the one thread, runs a round every so often
    fsm.py          FsmRound: the robot's FSM state, about once a second
    cameras.py      CameraRound: how the cameras are, from the camera relay, every 5 s
    microphone.py   MicRound: how loud the microphone is, twice a second
    live_poller.py   live_pollers(): which of them a live source runs

Each hands its answers out as messages on its own topic name (telemetry/constants.py), so the
snapshot, the recorder and a replay treat them like any other message. Intervals are there too.

A new one: a module with a round (`topic`, `ask()`) and one entry in live_pollers().
"""
