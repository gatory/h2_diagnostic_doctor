"""Control: the dashboard's commands to the robot, in layers, each with one job.

    transport   server/ws_server.py receives a browser's text; requests.parse_command() turns
                it into a Request, and Reply.to_json() is what goes back (to that browser only)
    auth        none for now: any browser connected to `server live` may command (research robot,
                harmless commands only). The command key is kept on branch feat/command_key;
                an origin check and a rate limit would go in this layer too
    service     service.CommandService: the args check, the queue (one at a time, MAX_WAITING),
                its own thread for the RPC calls, the volume poll and what the Features tab shows
    repository  log.CommandLog (each command as a JSON line in outputs/commands/)
    gateway     h2_bridge/robot_commands.py: the only code that calls the SDK's setters,
                check() refusing anything not in COMMANDS as the last guard

desk.CommandDesk puts them together (submit() = parse -> replay check -> service; every outcome is
replied and logged); setup.live_desk() builds the one `server live` uses.

WebSocket only, no REST: safety lives in the layers below the transport, not in its choice.
No argparse, rich or DDS set-up here (live_desk needs init_dds() done first, by the source).
"""
