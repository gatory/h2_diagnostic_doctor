"""live_pollers(): which pollers a live source runs, from its options."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

FSM_TIMEOUT_S = 0.5  # keep below fsm.py's FSM_POLL_S


@dataclass(frozen=True)
class PollerSpec:
    """How to make one poller. The live source makes it after DDS has started: the FSM poller needs DDS.

    name : str
        Short name, the key in LiveSource.poller_errors ("fsm", "cameras", "microphone").
    make : callable
        make(put) -> a PeriodicPoller, not started yet. If it raises, the source runs without it.
    failed : str
        Start of the message when make() raises, e.g. "can't ask the FSM state".
    """

    name: str
    make: Callable
    failed: str


def live_pollers(fsm=True, relay=None, microphone=None):
    """A PollerSpec for each poller to run.

    fsm: ask the robot's FSM state. relay: the camera relay's address, or None.
    microphone: the network interface to hear the microphone on, or None.
    """
    specs = []
    if fsm:
        specs.append(PollerSpec("fsm", _make_fsm_poller, "can't ask the FSM state"))
    if relay:
        specs.append(PollerSpec("cameras", partial(_make_camera_poller, relay), "can't ask the camera relay"))
    if microphone:
        specs.append(PollerSpec("microphone", partial(_make_mic_poller, microphone), "can't hear the microphone"))
    return specs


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
