"""Every fixed value telemetry uses, in one place: topic names, how often things run, limits, ports.

Plain data, no imports. What each robot topic carries (SDK class, expected rate) is in core_topics.py;
facts about the robot (joints, microphone stream) are in h2_bridge.robot; checkup's thresholds are in
checkup/limits.py.
"""

# ---------------------------------------------------------------- Topic names

# The robot's own topics. rt/lf/ are its low-rate copies: enough to watch, far cheaper to decode.
LOWSTATE = "rt/lf/lowstate"  # body: joints, pelvis IMU, hand-held controller
TORSO_IMU = "rt/lf/secondary_imu"
BATTERY = "rt/lf/bmsstate"
MAIN_BOARD = "rt/lf/mainboardstate"
HANDS = {"left": "rt/dex5/left/state", "right": "rt/dex5/right/state"}

# Not DDS topics: our own pollers ask a question on a timer and hand each answer out as a message on
# these names, so the snapshot, the recorder and a replay treat it like any other message. They're not
# in CORE_TOPICS, because topic checks (rates, dropped) are for DDS topics; whether an answer came is
# in the message itself. "h2doctor/", not "rt/", so they're never mistaken for the robot's.
FSM_TOPIC = "h2doctor/fsm"  # the FSM state (sources/pollers/fsm.py)
CAMERA_TOPIC = "h2doctor/cameras"  # how the cameras are (sources/pollers/cameras.py)
MIC_TOPIC = "h2doctor/microphone"  # how loud the microphone is, never the sound (sources/pollers/microphone.py)

# ---------------------------------------------------------------- The poll loop and the live source

POLL_SECS = 0.25  # how often the loop polls the source (and the consumers redraw)
RATE_WINDOW_S = 2.0  # "Hz now" looks back this far
MAX_PENDING = 10_000  # inbox cap (~30 s of core topics), so a stalled poll() can't use unbounded memory

# ---------------------------------------------------------------- Recordings

EXTENSION = "jsonl.gz"  # the only file type recordings use
COMPRESS_LEVEL = 6  # gzip: ~10x smaller for ~1% of a core; 9 costs 4x the CPU for ~9% smaller

# ---------------------------------------------------------------- The FSM poller

FSM_POLL_S = 1.0  # one fsm_id query a second
FSM_TIMEOUT_S = 0.5  # shorter than FSM_POLL_S: an unanswered query never delays the next one
NAMES_RETRY_S = 10.0  # until the FSM list is answered, ask for it again this often
# An FSM answer older than this means the poller has stopped (3 missed rounds): show the state as
# unknown. The dashboard uses the same 3 s (dashboard/src/ui/home/FSMStateBlock.tsx).
FSM_STALE_S = 3 * FSM_POLL_S

# ---------------------------------------------------------------- The camera poller

CAMERA_POLL_S = 5.0  # one /health a second would be wasted: the numbers change slowly
CHECK_TIMEOUT_S = 20.0  # a check takes ~2 s after each camera's first picture, at most ~10 s
HEALTH_TIMEOUT_S = 2.0  # /health answers at once

# ---------------------------------------------------------------- The mic poller

MIC_POLL_S = 0.5  # ~3 packets arrive in this time

# ---------------------------------------------------------------- `telemetry microphone` and `telemetry cameras`

LISTEN_HOST, LISTEN_PORT = "127.0.0.1", 8091  # the Listen page; this computer only, since it has no login
MIC_REDRAW_S = 0.1  # the level bar
MIC_SILENT_S = 2.0  # no packet for this long (they come every ~0.16 s): say the microphone may be off
CAMERA_CHECK_PAUSE_S = 1.0  # between two checks; shorter than the relay's 3 s linger, so the cameras stay open
