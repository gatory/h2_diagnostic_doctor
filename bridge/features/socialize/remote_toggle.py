"""One press of a button combo on the robot's remote = one toggle. Pure: no robot, no clock."""


class ComboPress:
    """Counts a press once, when exactly the combo is held; counts again only after the combo is let go."""

    def __init__(self, combo: list[str]):
        self.combo = frozenset(combo)
        self._armed = True

    def pressed(self, held: tuple[str, ...]) -> bool:
        if not self.combo <= set(held):
            self._armed = True
            return False
        if not self._armed:
            return False
        self._armed = False
        # An extra button makes it a different combo, which belongs to Unitree.
        return set(held) == self.combo
