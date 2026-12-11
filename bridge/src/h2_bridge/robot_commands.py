"""The commands h2_bridge may send to the robot: speaker volume and light strip colour, nothing else.

    init_dds("eth10", 0)
    commands = RobotCommands()
    args = check("set_volume", {"volume": 60})   # the cleaned args, or raises CommandError
    commands.run("set_volume", args)             # Answer(name="set_volume", code=0, value=None, ...)

The only place h2_bridge sends anything that changes the robot. Every command is
named in COMMANDS, with the range of each argument; check() refuses anything else
before it gets near the robot. All of them are in the harmless tier (CLAUDE.md):
they change the speaker's volume or the light strip and never move the robot. The SDK's
AudioClient also carries TTS, PlayStream and the ASR call: it's created here and never handed out.

Who may send them, and how they reach here, is control/'s job (the gateway is this module):
a command key, one command at a time, each one logged.
Needs init_dds() first (it uses the SDK's DDS setup).
"""

import time

from h2_bridge.robot_queries import Answer

LIGHT_MAX = 255


class CommandError(ValueError):
    """A command that isn't allowed, or whose arguments are wrong. Nothing was sent."""


def _int_in(args, key, low, high):
    value = args.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise CommandError(f"{key} must be a whole number from {low} to {high}, got {value!r}")
    return value


def _check_volume(args):
    return {"volume": _int_in(args, "volume", 0, 100)}


def _check_led(args):
    return {key: _int_in(args, key, 0, LIGHT_MAX) for key in ("r", "g", "b")}


# name -> (argument check, what it does). The allowlist: add one only after reading its SDK code.
COMMANDS = {
    "set_volume": (_check_volume, "speaker volume, 0-100 (AudioClient.SetVolume)"),
    "set_led": (_check_led, "light strip colour, r/g/b 0-255 (AudioClient.LedControl)"),
}


def check(name, args):
    """The cleaned arguments of command `name`, or raise CommandError (unknown name, bad args)."""
    if name not in COMMANDS:
        raise CommandError(f"unknown command {name!r}; allowed: {', '.join(COMMANDS)}")
    if not isinstance(args, dict):
        raise CommandError("args must be an object")
    return COMMANDS[name][0](args)


class RobotCommands:
    """Runs the commands in COMMANDS, and nothing else. Create it after init_dds()."""

    def __init__(self, timeout_s=2.0, client=None):
        """client: a fake AudioClient, for tests; by default the SDK's."""
        if client is None:
            from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient

            client = AudioClient()
            client.SetTimeout(timeout_s)
            client.Init()
        self.__client = client  # name-mangled: not meant to be reached from outside

    def run(self, name, args):
        """Check, then send command `name`; returns an Answer (code 0: the robot accepted it).
        Raises CommandError, before sending anything, if check() refuses it."""
        args = check(name, args)
        start = time.monotonic()
        try:
            code = self._send(name, args)
        except Exception:  # the SDK raises on bad JSON in an answer
            code = 3106
        return Answer(name, code, None, time.monotonic() - start)

    def _send(self, name, args):
        client = self.__client
        if name == "set_volume":
            return client.SetVolume(args["volume"])
        if name == "set_led":
            return client.LedControl(args["r"], args["g"], args["b"])
        raise CommandError(name)  # unreachable: check() already refused it
