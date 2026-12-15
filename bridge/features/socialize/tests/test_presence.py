"""When does a height in the picture become "someone came" or "someone left"?"""

import pytest

from machine import PersonLost, PersonSeen
from presence import Presence

NEAR, FAR, NOBODY = 0.8, 0.2, 0.0


def events(*spans, presence=None):
    """spans: (height, seconds), looked at every 0.25 s -> [(time, event)]"""
    presence = presence or Presence(near_height=0.5, gone_s=4.0)
    now, found = 0.0, []
    for height, seconds in spans:
        for _ in range(round(seconds / 0.25)):
            event = presence.update(height, now)
            if event is not None:
                found.append((now, event))
            now += 0.25
    return found


def test_someone_comes_stays_and_leaves():
    assert events((NOBODY, 1), (NEAR, 10), (NOBODY, 10)) == [(1.0, PersonSeen()), (14.75, PersonLost())]


def test_far_away_does_not_count():
    assert events((FAR, 10)) == []


def test_passer_by_is_gone_before_the_greeting():
    (seen_at, _), (lost_at, lost) = events((NEAR, 1), (NOBODY, 5))
    assert lost == PersonLost()
    assert lost_at - seen_at < 2.0


@pytest.mark.parametrize("gap_s", [0.25, 1, 3.5])
def test_a_settled_person_may_be_missed_for_a_while(gap_s):
    assert events((NEAR, 5), (NOBODY, gap_s), (NEAR, 5)) == [(0.0, PersonSeen())]


def test_one_missed_picture_on_arrival_is_fine():
    assert events((NEAR, 0.5), (NOBODY, 0.25), (NEAR, 5)) == [(0.0, PersonSeen())]


def test_half_a_step_back_is_not_leaving():
    assert events((0.55, 5), (0.4, 20)) == [(0.0, PersonSeen())]


def test_hovering_at_the_limit_does_not_flicker():
    assert events(*[(0.51, 0.5), (0.49, 0.5)] * 20) == [(0.0, PersonSeen())]


def test_a_camera_break_does_not_count_as_absence():
    presence = Presence(near_height=0.5, gone_s=4.0)
    presence.update(NEAR, 0)
    presence.update(NEAR, 5)
    presence.camera_back(60)
    assert presence.update(NOBODY, 60.25) is None
    assert presence.update(NOBODY, 64) == PersonLost()
