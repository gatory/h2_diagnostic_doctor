"""The numbers checkup's rules compare with. Change one here to make a rule stricter or looser.

"measured" means on the healthy robot: docs/robot_findings.md. The other numbers are our own choice, to
correct as we learn more. Facts about the robot, like joint limits, are in h2_bridge.robot.

A *_MARGIN is how far back a value must go before its warning clears (rules/grading.py).
"""

# ----- Preflight -----

PREFLIGHT_S = 10.0  # how long a checkup listens by default; longer than FROZEN_S, so stuck readings show

# ----- Topics -----

TOPIC_STARTUP_GRACE_S = 3.0  # no message this long after the start: silent (fail)
RATE_OK = 0.8  # below this part of the expected rate: slow (warn)
STALE_PERIODS = 5  # this many messages late: stale (fail)...
STALE_MIN_S = 0.5  # ...but never sooner than this

# ----- Body joints (rad) -----

JOINT_AT_LIMIT = 0.02  # this close to a limit: at it (warn). measured: 0.054 away at rest, except head_pitch
JOINT_PAST_LIMIT = 0.02  # this far beyond: forced past it (fail). measured: head_pitch rests 0.003 past
JOINT_LIMIT_MARGIN = 0.01

# ----- Readings that don't change (warn) -----

FROZEN_S = 5.0  # body joints. measured: at most 1.14 s
HAND_FROZEN_S = 5.0  # hand motors. measured: at most 0.11 s
FROZEN_MIN_SAMPLES = 10  # and at least this many messages: a fast replay sees only a few in 5 s
HAND_AT_STOP = 0.05  # rad from an end of its range, a hand motor's reading can't change. measured: 0.035

# ----- Battery -----

CELL_SPREAD_WARN_MV = 50  # highest minus lowest cell. measured: 11-30
CELL_SPREAD_FAIL_MV = 100
CELL_SPREAD_MARGIN_MV = 10
SOC_WARN = 20  # charge, %
SOC_FAIL = 10
SOC_MARGIN = 2

# ----- IMUs (rad) -----

IMU_RESIDUAL_WARN = 0.15  # pelvis and torso disagree by this much. measured: at most 0.041
IMU_RESIDUAL_FAIL = 0.30
IMU_RESIDUAL_MARGIN = 0.03

# ----- Cameras -----

CAMERA_FPS_OK = 0.5  # below this part of the rate we ask for: slow (warn)
CAMERA_RESULT_STALE_S = 25.0  # no news for this long (warn). It comes every 5 s, but a check can take ~10 s
