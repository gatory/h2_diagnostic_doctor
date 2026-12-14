"""live_desk(): the CommandDesk `server live` uses, from the voice service's clients and the log.

    desk = live_desk("eth10", say=lambda text, warn=False: print(text), echo=print_one)   # after init_dds()

If the voice clients can't be made, it says why and the desk refuses every command (the telemetry
matters more than the commands). What to say goes to say(text, warn): this module never prints.
"""

from h2_bridge.control.desk import CommandDesk
from h2_bridge.control.log import CommandLog


def live_desk(interface, say, echo=None):
    """A started CommandDesk for the live robot. Needs init_dds() first (the clients use the SDK's DDS set-up).

    say(text, warn): one line for the person running the server; warn=True for a problem.
    echo(entry): also show each command as it's logged (log.CommandLog).
    """
    from h2_bridge.robot_commands import RobotCommands
    from h2_bridge.robot_queries import RobotQueries

    queries = robot = robot_error = None
    try:
        queries = RobotQueries(timeout_s=1.0, services=("voice",))
        robot = RobotCommands()
    except Exception as e:  # the telemetry matters more: serve without them
        robot_error = f"can't reach the voice service client: {e}"
        say(robot_error, True)
    else:
        say("Commands: on (volume and light strip, any connected browser); logged to outputs/commands/.", False)
    return CommandDesk(live=True, robot=robot, queries=queries, robot_error=robot_error,
                       log=CommandLog(interface, echo)).start()
