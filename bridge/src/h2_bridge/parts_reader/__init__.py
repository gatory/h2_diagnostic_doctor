"""Parts readers: turn raw message data into plain named values, one module per part of the robot.

Each module has the part's dataclass(es) and a read_* function that builds one from a message's data.

    imu.py         Imu, read_imu                             IMUState_ (pelvis, torso, hands)
    body.py        Joint, Body, read_body                    LowState_: the 31 body joints, the pelvis IMU
    remote.py      read_remote                               LowState_.wireless_remote: the hand-held controller
    hands.py       HandMotor, Hand, read_hand                HandState_ (Dex5)
    power.py       Battery, Board, read_battery, read_board  BmsState_, MainBoardState_
    fsm.py         Fsm, read_fsm                             the FSM poller's messages (FSM_TOPIC)
    cameras.py     CameraHealth, Cameras, read_cameras       the camera poller's messages (CAMERA_TOPIC)
    microphone.py  Microphone, read_microphone               the microphone poller's messages (MIC_TOPIC)

If the data has an unexpected shape, read_* raises (KeyError, IndexError, TypeError, ValueError).
SnapshotBuilder catches that and lists the topic in `bad`.

Rules:
- Each field is read here and nowhere else. Other code uses these values, not the raw data.
- Import only h2_bridge.robot and h2_bridge.utils. Times and ages come in as arguments.
"""
