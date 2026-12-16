"""The hand-held controller: LowState_.wireless_remote -> Remote (decoded by robot/remote.py)."""

from h2_bridge.robot.remote import decode_remote


def read_remote(lowstate):
    """A LowState_ dict -> Remote: the controller's buttons and sticks (robot/remote.py)."""
    return decode_remote(lowstate["wireless_remote"])
