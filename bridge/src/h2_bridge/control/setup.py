"""live_desk(): the CommandDesk `server live` uses, from the key, the voice service's clients and the log.

    desk = live_desk("eth10", say=lambda text, warn=False: print(text), echo=print_one)   # after init_dds()

Without a key it still asks the volume (a getter), but never makes the setters' client (the gateway).
If the voice clients can't be made, it says why and the desk refuses every command (the telemetry
matters more than the commands). What to say goes to say(text, warn): this module never prints.
"""

from h2_bridge.control.command_key import KEY_VARIABLE, BadKeyError, load_key
from h2_bridge.control.desk import CommandDesk
from h2_bridge.control.log import CommandLog


def live_desk(interface, say, echo=None):
    """A started CommandDesk for the live robot. Needs init_dds() first (the clients use the SDK's DDS set-up).

    say(text, warn): one line for the person running the server; warn=True for a problem.
    echo(entry): also show each command as it's logged (log.CommandLog).
    """
    from h2_bridge.robot_commands import RobotCommands
    from h2_bridge.robot_queries import RobotQueries

    try:
        key = load_key()
    except BadKeyError as e:
        say(f"{e}: commands are off", True)
        key = None
    queries = robot = robot_error = None
    try:
        queries = RobotQueries(timeout_s=1.0, services=("voice",))
        if key is not None:
            robot = RobotCommands()
    except Exception as e:  # the telemetry matters more: serve without them
        robot_error = f"can't reach the voice service client: {e}"
        say(robot_error, True)
    if key is None:
        say(f"Commands: off (no {KEY_VARIABLE}); read-only.", False)
    else:
        say("Commands: on for browsers that send the key; logged to outputs/commands/.", False)
    return CommandDesk(key, live=True, robot=robot, queries=queries, robot_error=robot_error,
                       log=CommandLog(interface, echo)).start()
