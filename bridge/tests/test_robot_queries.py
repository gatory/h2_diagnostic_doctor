"""robot_queries: only the allowlisted getters are reachable, and answers unpack the SDK's shapes.
robot/fsm.py: the gears' FSM ids. No robot."""

import pytest

from h2_bridge.robot_queries import QUERIES, RobotQueries, fsm_names


class _FakeClient:
    """Answers every getter; records every call, and has the SDK's commands too (which must never run)."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail or set()

    def __getattr__(self, method):
        def call():
            self.calls.append(method)
            if method in self.fail:
                return 3104, None
            if method == "GetAvailableFsmIds":
                return 0, [0, 1, 4], ["zero torque", "damping", "stand"]
            if method == "CheckMode":
                return 0, {"name": "ai", "form": "0"}
            return 0, 4
        return call


def _queries(**fake):
    clients = {"motion_switcher": _FakeClient(**fake), "loco": _FakeClient(**fake), "voice": _FakeClient(**fake)}
    return RobotQueries(clients=clients), clients


def test_only_allowlisted_getters_are_called():
    queries, clients = _queries()
    queries.ask_all()
    called = clients["motion_switcher"].calls + clients["loco"].calls + clients["voice"].calls
    assert sorted(called) == sorted(method for _, method, _ in QUERIES.values())
    assert all(m.startswith(("Get", "Check")) for m in called)


def test_anything_off_the_allowlist_is_refused():
    queries, clients = _queries()
    with pytest.raises(KeyError):
        queries.ask("SetFsmId")
    with pytest.raises(KeyError):
        queries.ask("ReleaseMode")
    assert not hasattr(queries, "clients") and not hasattr(queries, "_clients")  # the SDK clients aren't handed out
    assert clients["loco"].calls == []


def test_answers_unpack_the_sdks_shapes():
    queries, _ = _queries()
    answers = {a.name: a for a in queries.ask_all()}
    assert answers["fsm_id"].value == 4 and answers["fsm_id"].ok and answers["fsm_id"].error == ""
    assert answers["motion_mode"].value == {"name": "ai", "form": "0"}
    assert answers["available_fsms"].value == ([0, 1, 4], ["zero torque", "damping", "stand"])


def test_an_unanswered_query_has_no_value_and_says_why():
    queries, _ = _queries(fail={"GetFsmId"})
    answer = queries.ask("fsm_id")
    assert not answer.ok and answer.value is None and answer.error == "no answer (timeout)"


# ---------------------------------------------------------------- FSM names and gears


def test_fsm_names_come_from_the_available_list():
    queries, _ = _queries()
    assert fsm_names(queries.ask("available_fsms")) == {0: "zero torque", 1: "damping", 4: "stand"}
    unanswered, _ = _queries(fail={"GetAvailableFsmIds"})
    assert fsm_names(unanswered.ask("available_fsms")) == {}


def test_gears_match_the_remote_walkthrough():
    from h2_bridge.robot.fsm import GEAR_LABELS, GEARS, gear_of

    # 2026-11-27, `discovery modes --map` on the H2 (each gear set with the remote, the FSM id read)
    assert [fsm_id for fsm_id, _ in GEARS.values()] == [0, 1, 4, 601, 703]
    assert list(GEAR_LABELS) == list(GEARS)
    assert gear_of(4) == "ready" and gear_of(703) == "walk2"
    assert gear_of(3) is None and gear_of(100101) is None  # Sit, a motion clip: not gears


def test_service_names_match_the_sdk_clients():
    """The getters probe shows each getter under its service's real name: LocoClient asks "sport", not "loco"."""
    from unitree_sdk2py.comm.motion_switcher.motion_switcher_api import MOTION_SWITCHER_SERVICE_NAME
    from unitree_sdk2py.g1.audio.g1_audio_api import AUDIO_SERVICE_NAME
    from unitree_sdk2py.h2.loco.h2_loco_api import LOCO_SERVICE_NAME

    from h2_bridge.robot_queries import SERVICE_NAMES, SERVICES

    assert SERVICE_NAMES == {"motion_switcher": MOTION_SWITCHER_SERVICE_NAME, "loco": LOCO_SERVICE_NAME,
                             "voice": AUDIO_SERVICE_NAME}
    assert set(SERVICE_NAMES) == set(SERVICES)
