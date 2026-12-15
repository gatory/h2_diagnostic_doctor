"""Turns "how tall is the nearest person in this picture" into PersonSeen / PersonLost. Pure: no camera, no clock."""

from machine import PersonLost, PersonSeen

STEP_BACK = 0.7  # once here, a person may shrink to this share of near_height before they count as away
SETTLE_S = 2.0
PASSER_BY_GAP_S = 0.5


class Presence:
    """Someone who has stayed SETTLE_S may be out of view for gone_s (turned away, missed by the detector);
    before that they are gone after PASSER_BY_GAP_S, so a passer-by isn't greeted."""

    def __init__(self, near_height: float, gone_s: float):
        self.near_height = near_height
        self.gone_s = gone_s
        self.here = False
        self._arrived_at = 0.0
        self._last_near_at = 0.0

    def update(self, height: float, now: float) -> PersonSeen | PersonLost | None:
        """`height`: the tallest person's share of the picture's height, 0.0 with nobody in it."""
        if height >= self.near_height * (STEP_BACK if self.here else 1.0):
            self._last_near_at = now
            if not self.here:
                self.here = True
                self._arrived_at = now
                return PersonSeen()
            return None
        settled = self._last_near_at - self._arrived_at >= SETTLE_S
        if self.here and now - self._last_near_at >= (self.gone_s if settled else PASSER_BY_GAP_S):
            self.here = False
            return PersonLost()
        return None

    def camera_back(self, now: float) -> None:
        """Time without pictures says nothing about the person: start counting their absence from now."""
        self._last_near_at = now
