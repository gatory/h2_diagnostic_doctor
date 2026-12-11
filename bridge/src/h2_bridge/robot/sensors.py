"""Sensor facts: how many slots of each array carry data, and what they are.

    NUM_BMS_CELLS         battery cells in BmsState_.cell_vol
    NUM_MAINBOARD_TEMPS   temperatures in MainBoardState_.temperature
    MIC_*                 the microphone array's stream (not DDS): its name in discovery, address, format
    THOR_VIDEO_DEVICES    what each of the Thor's video devices is

Plain data, no imports from telemetry. Details: docs/robot_findings.md.
"""

# ---------------------------------------------------------------- Battery (rt/lf/bmsstate)
# cell_vol[0..17] are the 18 cells in mV (they sum to bmsvoltage[0]); [18..39] unused.
NUM_BMS_CELLS = 18

# ---------------------------------------------------------------- Main board (rt/lf/mainboardstate)
# temperature[0..3] are °C (probably); which board parts they are is unknown. [4..5] unused.
NUM_MAINBOARD_TEMPS = 4

# ---------------------------------------------------------------- IMUs
# Two IMUs (T1): the main one in the PELVIS rides inside LowState_.imu_state
# (rt/lf/lowstate); the second, in the TORSO above the waist, is rt/lf/secondary_imu.
# Their difference is the waist's rotation.


# ---------------------------------------------------------------- Microphones (docs/voice.md)
# The 4-microphone array is wired to PC1, which sends its audio as UDP multicast (not DDS),
# only in a voice mode with the microphone on (none in close interaction mode, remote L1+L2).
# One 5120-byte packet about every 160 ms: 16 kHz, 16-bit, mono.
MIC_NAME = "microphone array (PC1)"
MIC_GROUP, MIC_PORT = "239.168.123.161", 5555
MIC_SAMPLE_RATE = 16000
MIC_SAMPLE_BYTES = 2  # 16-bit
MIC_CHANNELS = 1
MIC_PACKET_BYTES = 5120

# ---------------------------------------------------------------- Cameras (docs/cameras.md)
# The Thor's video devices (GMSL2 board, 4 ports). The wrist cameras are on PC2, seen only through the relay.
THOR_VIDEO_DEVICES = {
    "video0": "head left eye (Argus sensor 0)",
    "video1": "head right eye (Argus sensor 1)",
    "video2": "port cam_2 (YUV, nothing plugged in so far)",
    "video3": "port cam_3 (YUV, nothing plugged in so far)",
}
