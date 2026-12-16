"""Parts: raw message data -> plain named values, one module per part of the robot.

Each module has a part's frozen dataclass(es) and the read_* function that builds one
from one message's data (a dict from msg_to_dict, or a poller's plain data). A read_*
raises on a wrong shape (KeyError, IndexError, TypeError, ValueError, ...): the caller
decides what that means (telemetry's SnapshotBuilder lists the topic in `bad`).

    imu.py      Imu, read_imu                            IMUState_ (in LowState_, HandState_, secondary_imu)
    body.py     Joint, Body, read_body                   LowState_: the 31 body joints by name, the pelvis IMU
    remote.py   read_remote                              LowState_.wireless_remote -> robot.remote.Remote
    hands.py    HandMotor, Hand, read_hand               HandState_ (Dex5)
    power.py    Battery, Board, read_battery, read_board BmsState_, MainBoardState_
    fsm.py      Fsm, read_fsm                            the FSM poller's data (FSM_TOPIC)
    cameras.py  CameraHealth, Cameras, read_cameras      the camera poller's data (CAMERA_TOPIC)
    microphone.py  Microphone, read_microphone          the mic poller's data (MIC_TOPIC)

Rules: import only h2_bridge.robot and h2_bridge.utils (no DDS, no telemetry, no clock:
a time or an age comes in as an argument). Each field is decoded here and only here;
everyone else builds off these parts, never their own reading of the raw data.
Dependencies: robot <- parts <- telemetry <- checkup / server.
"""
