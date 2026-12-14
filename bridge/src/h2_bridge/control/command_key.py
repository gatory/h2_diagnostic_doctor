"""The command key: the shared secret a browser must send with every command.

    key = load_key()          # str, or None: commands are off
    key_matches(given, key)   # constant-time compare

The key comes from the environment variable H2_COMMAND_KEY, or else from a line
`H2_COMMAND_KEY=...` in bridge/.env (git-ignored; never commit a key). No key, or
one shorter than MIN_KEY_LENGTH, means commands are off: the boot service stays
read-only until someone sets one. The dashboard asks for the key in Settings and
keeps it in that browser only.

It keeps visitors on the lab network from changing things by accident; it's not
strong security: ws:// is unencrypted, so anyone capturing the traffic can read it.
"""

import hmac
import os

from h2_bridge.constants import BRIDGE_ROOT

KEY_VARIABLE = "H2_COMMAND_KEY"
ENV_FILE = BRIDGE_ROOT / ".env"
MIN_KEY_LENGTH = 8


class BadKeyError(ValueError):
    """The key that was set is too short to use."""


def load_key(environ=None, env_file=ENV_FILE):
    """The command key, or None if none is set. Raises BadKeyError if the one set is too short."""
    environ = os.environ if environ is None else environ
    key = environ.get(KEY_VARIABLE) or _from_env_file(env_file)
    if not key:
        return None
    if len(key) < MIN_KEY_LENGTH:
        raise BadKeyError(f"{KEY_VARIABLE} is {len(key)} characters; use at least {MIN_KEY_LENGTH}")
    return key


def key_matches(given, key):
    """True if `given` is the key. Constant time, so timing doesn't leak how much of it was right."""
    if not isinstance(given, str) or key is None:
        return False
    return hmac.compare_digest(given.encode(), key.encode())


def _from_env_file(path):
    """H2_COMMAND_KEY's value in a KEY=VALUE file (quotes and `export ` allowed), or None."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, sep, value = line.partition("=")
        if sep and name.strip() == KEY_VARIABLE:
            return value.strip().strip("'\"") or None
    return None
