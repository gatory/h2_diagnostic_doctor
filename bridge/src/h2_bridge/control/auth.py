"""Auth: may this Request go on to the service? Called before the service sees it.

    check = KeyCheck(load_key())
    check.off_reason            # None, or why commands are off ("no H2_COMMAND_KEY set ...")
    check.refusal(request)      # None, or why this request is refused

Today the key only (command_key.py). Planned here too: an origin check and a rate limit.
The key stops accidents, not attackers: ws:// is unencrypted.
"""

from h2_bridge.control.command_key import KEY_VARIABLE, key_matches


class KeyCheck:
    """Commands need a key on the bridge, and every request must carry the same one."""

    def __init__(self, key):
        """key: command_key.load_key()'s answer; None turns commands off."""
        self._key = key

    @property
    def off_reason(self):
        """Why every command is refused, in words; None when a key is set."""
        if self._key is None:
            return f"no {KEY_VARIABLE} set on the bridge (bridge/.env)"
        return None

    def refusal(self, request):
        """Why `request` may not go on, or None if it may."""
        if self.off_reason:
            return f"commands are off: {self.off_reason}"
        if not key_matches(request.key, self._key):
            return "wrong command key (set it in the dashboard's Settings)"
        return None
