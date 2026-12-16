"""Telemetry's fixed values. Plain data, no imports.

SDK message classes: core_topics.py. Robot facts: h2_bridge.robot. Health limits: checkup/limits.py.
"""

# ----- Robot topics (rt/lf/ = low-rate copies) -----

LOWSTATE = "rt/lf/lowstate"  # joints, pelvis IMU, remote
TORSO_IMU = "rt/lf/secondary_imu"
BATTERY = "rt/lf/bmsstate"
MAIN_BOARD = "rt/lf/mainboardstate"
HANDS = {"left": "rt/dex5/left/state", "right": "rt/dex5/right/state"}

# ----- Our own topics, filled by sources/pollers/ (not on DDS) -----

FSM_TOPIC = "h2doctor/fsm"
CAMERA_TOPIC = "h2doctor/cameras"
MIC_TOPIC = "h2doctor/microphone"  # the level, never the sound

# ----- Poll loop -----

POLL_SECS = 0.25  # time between polls
RATE_WINDOW_S = 2.0  # Hz is measured over this long
MAX_PENDING = 10_000  # most messages waiting, ~30 s

# ----- Recordings -----

EXTENSION = "jsonl.gz"
COMPRESS_LEVEL = 6  # gzip; 9 costs 4x the CPU for ~9% smaller

# ----- FSM poller -----

FSM_POLL_S = 1.0
FSM_TIMEOUT_S = 0.5  # keep below FSM_POLL_S
NAMES_RETRY_S = 10.0  # until the robot lists its FSM names
FSM_STALE_S = 3 * FSM_POLL_S  # older = unknown; same value in the dashboard's FSMStateBlock.tsx

# ----- Camera poller -----

CAMERA_POLL_S = 5.0
CHECK_TIMEOUT_S = 20.0  # a check can take ~10 s
HEALTH_TIMEOUT_S = 2.0

# ----- Microphone poller -----

MIC_POLL_S = 0.5  # ~3 packets

# ----- `telemetry microphone` and `telemetry cameras` -----

LISTEN_HOST, LISTEN_PORT = "127.0.0.1", 8091  # this computer only: the page has no login
MIC_REDRAW_S = 0.1
MIC_SILENT_S = 2.0  # then say it may be off
CAMERA_CHECK_PAUSE_S = 1.0  # keep below the relay's LINGER_S (3 s), so the cameras stay open
