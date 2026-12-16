"""The WebSocket server: streams Snapshots and checkup's verdicts to the dashboard, and receives its commands.

    messages.py    Snapshot + Checkup -> one JSON-safe message (the API contract)
    ws_server.py   WebSocketServer: the asyncio server, in its own thread; publish() from any thread
    publisher.py   SnapshotPublisher: the poll-loop consumer that feeds the server

No argparse, rich or DDS here (the command is cli/server_commands.py). The server doesn't judge what a
browser sends: it hands the text to h2_bridge/control/, which checks and runs the commands.
"""
