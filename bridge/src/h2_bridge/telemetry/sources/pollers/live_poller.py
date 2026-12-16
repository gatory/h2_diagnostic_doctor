"""Which pollers a live source runs: live_pollers() turns its options into a list of PollerSpecs."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from h2_bridge.telemetry.constants import FSM_TIMEOUT_S


@dataclass(frozen=True)
class PollerSpec:
    """How to make one poller, once DDS has started (the FSM's RPC clients need init_dds() first).

    name : str
        Short name, the key in LiveSource.poller_errors ("fsm", "cameras", "microphone").
    make : callable
        make(put) -> a started-able poller (PeriodicPoller). May raise: the source then runs without it.
    failed : str
        Start of the message when make() raises, e.g. "can't ask the FSM state".
    """

    name: str
    make: Callable
    failed: str


def live_pollers(fsm=True, relay=None, microphone=None):
    """The pollers a live source runs besides DDS: the one place the options become pollers.

    fsm: ask the robot's FSM state (FsmPoller). relay: the camera relay's address, or None (CameraPoller).
    microphone: the interface to hear the microphone on, or None (MicPoller).
    """
    plans = []
    if fsm:
        plans.append(PollerSpec("fsm", _make_fsm_poller, "can't ask the FSM state"))
    if relay:
        plans.append(PollerSpec("cameras", partial(_make_camera_poller, relay), "can't ask the camera relay"))
    if microphone:
        plans.append(PollerSpec("microphone", partial(_make_mic_poller, microphone), "can't hear the microphone"))
    return plans


def _make_fsm_poller(put):
    from h2_bridge.robot_queries import RobotQueries
    from h2_bridge.telemetry.sources.pollers.fsm import FsmPoller

    queries = RobotQueries(timeout_s=FSM_TIMEOUT_S, services=("loco",))  # after init_dds(): it uses the SDK's DDS setup
    return FsmPoller(queries, put)


def _make_camera_poller(relay, put):
    from h2_bridge.telemetry.sources.pollers.cameras import CameraPoller

    return CameraPoller(relay, put)


def _make_mic_poller(interface, put):
    from h2_bridge.telemetry.sources.pollers.microphone import MicPoller

    return MicPoller(interface, put)
