"""Fixed values that more than one part of the bridge uses. One that a single file uses stays in that file."""

# The camera relay (bridge/camera_relay/relay.py, a separate program): `--relay` with no address
# means this one, on the same computer as the bridge.
RELAY_URL = "http://127.0.0.1:8090"
