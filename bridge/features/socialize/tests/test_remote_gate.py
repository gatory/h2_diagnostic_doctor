"""The remote's button combo turns socialize mode on and off."""

import pytest

from machine import Toggle
from remote_toggle import ComboPress
from stages import RemoteGate


class FakeRobot:
    def on_buttons(self, listener):
        self.hold = listener


def presses(*readings):
    combo = ComboPress(["R2", "A"])
    return [combo.pressed(held) for held in readings]


def test_holding_the_combo_counts_once():
    assert presses(("R2",), ("R2", "A"), ("R2", "A"), ("R2", "A")) == [False, True, False, False]


def test_counts_again_after_letting_go():
    assert presses(("R2", "A"), (), ("R2", "A")) == [True, False, True]


def test_button_order_does_not_matter():
    assert presses(("A", "R2")) == [True]


def test_an_extra_button_is_another_combo_until_let_go():
    assert presses(("L2", "R2", "A"), ("R2", "A"), (), ("R2", "A")) == [False, False, False, True]


def test_gate_starts_off_and_toggles_per_press():
    robot, events = FakeRobot(), []
    RemoteGate({"buttons": ["R2", "A"]}, lambda: robot).start(events.append)
    assert events == []
    for held in [("R2", "A"), ("R2", "A"), (), ("R2", "A")]:
        robot.hold(held)
    assert events == [Toggle(), Toggle()]


@pytest.mark.parametrize("buttons", [["R2", "Z"], []])
def test_bad_buttons_are_refused(buttons):
    with pytest.raises(ValueError, match="known: R1"):
        RemoteGate({"buttons": buttons}, FakeRobot)
