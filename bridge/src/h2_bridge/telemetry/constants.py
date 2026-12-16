"""Fixed values that more than one file uses. One used in a single file lives in that file.

Plain data, no imports. SDK message classes: core_topics.py. Robot facts: h2_bridge.robot.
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

# ----- The rest -----

POLL_SECS = 0.25  # time between polls
RATE_WINDOW_S = 2.0  # Hz is measured over this long
EXTENSION = "jsonl.gz"  # recordings
