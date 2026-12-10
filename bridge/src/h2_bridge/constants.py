"""Constants for H2 Doctor Bridge"""

from pathlib import Path

# Defaults for DDS Configuration, may override per run with --iface / --domain.
DDS_DEFAULTS = {
    "interface": "eth10",
    "domain_id": 0
}

# Defaults for `h2-doctor server`. 0.0.0.0: every interface, since the dashboard runs on another machine.
SERVER_DEFAULTS = {
    "host": "0.0.0.0",
    "port": 8765,
    "rate_hz": 30.0,
}

# The camera relay (bridge/camera_relay/relay.py, a separate program): `--relay` with no address
# means this one, on the same computer as the bridge.
RELAY_URL = "http://127.0.0.1:8090"

BRIDGE_ROOT =Path(__file__).resolve().parents[2]
OUTPUT_DIR = BRIDGE_ROOT / "outputs"
CACHE_DIR = BRIDGE_ROOT / "cache"  # the program's own state (vs. results in OUTPUT_DIR)
