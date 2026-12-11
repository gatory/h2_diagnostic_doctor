"""The robot's inputs worth building on, grouped by sense, then the remote control, space (lidar)
and the outputs. A topic carrying several senses is split by field (/lf/lowstate: motor_state,
imu_state, wireless_remote). Hand-written:
`h2-doctor discovery` checks each one against a scan, so one that's missing shows up as not seen
instead of being silently absent.

Names are the ones a scan uses: short topic names ("/lf/lowstate"), service names ("/api/voice"),
getter names (robot_queries.QUERIES), the camera relay's names ("head/0"), the microphone stream's.
Only what's useful for features is here; everything else in a scan is counted as "not catalogued".
Plain data, no imports from discovery. Sources: docs/robot_findings.md, docs/voice.md, docs/cameras.md.
"""

from dataclasses import dataclass

from h2_bridge.robot.sensors import MIC_GROUP, MIC_NAME, MIC_PORT


@dataclass(frozen=True)
class Input:
    """One input. `kind` says where the scan looks for it (KINDS)."""

    kind: str
    name: str
    what: str
    in_topic: str | None = None  # a field: the topic it's sent in
    through_service: str | None = None  # an output: the service that carries it
    device: str | None = None  # a camera: the Thor's video device, seen even when the relay isn't running
    reach: str = ""  # how to get at it, when the scan can't tell (streams, outputs)


@dataclass(frozen=True)
class InputGroup:
    name: str
    doc: str  # the .md file to read more
    inputs: tuple


TOPIC, FIELD, SERVICE, GETTER, CAMERA, STREAM, OUTPUT = (
    "topic", "field", "service", "getter", "camera", "stream", "output")
KINDS = (TOPIC, FIELD, SERVICE, GETTER, CAMERA, STREAM, OUTPUT)


FINDINGS, CAMERAS, VOICE = "docs/robot_findings.md", "docs/cameras.md", "docs/voice.md"

INPUT_GROUPS = (
    InputGroup("Sight", CAMERAS, (
        Input(CAMERA, "head/0", "head, left eye", device="video0"),
        Input(CAMERA, "head/1", "head, right eye", device="video1"),
        Input(CAMERA, "wrist/0", "left wrist"),
        Input(CAMERA, "wrist/1", "right wrist"),
    )),
    InputGroup("Hearing", VOICE, (
        Input(STREAM, MIC_NAME, "raw audio, 16 kHz mono", reach=f"UDP multicast {MIC_GROUP}:{MIC_PORT}"),
        Input(TOPIC, "/audio_msg", "recognised speech, as text"),
    )),
    InputGroup("Touch", FINDINGS, (
        Input(TOPIC, "/dex5/left/state", "left hand pressure pads"),
        Input(TOPIC, "/dex5/right/state", "right hand pressure pads"),
    )),
    InputGroup("Balance", FINDINGS, (
        Input(FIELD, "imu_state", "pelvis IMU", in_topic="/lf/lowstate"),
        Input(TOPIC, "/lf/secondary_imu", "torso IMU"),
        Input(TOPIC, "/dog_imu_raw", "IMU, ROS type (unconfirmed)"),
    )),
    InputGroup("Proprioception", FINDINGS, (
        Input(TOPIC, "/lf/lowstate", "body state, low rate"),
        Input(TOPIC, "/lowstate", "body state, full rate"),
        Input(FIELD, "motor_state", "joint angle, speed, torque", in_topic="/lf/lowstate"),
    )),
    InputGroup("Interoception", FINDINGS, (
        Input(TOPIC, "/lf/bmsstate", "battery"),
        Input(TOPIC, "/lf/secondary_bmsstate", "second battery state (unconfirmed)"),
        Input(TOPIC, "/lf/mainboardstate", "main board temperatures"),
        Input(SERVICE, "/api/sport", "walking controller"),
        Input(GETTER, "fsm_id", "current mode"),
        Input(GETTER, "available_fsms", "every mode"),
        Input(GETTER, "motion_mode", "which controller is in charge"),
        Input(TOPIC, "/lf/sportmodestate", "walking state (unconfirmed)"),
    )),
    InputGroup("Remote control", FINDINGS, (
        Input(FIELD, "wireless_remote", "buttons and sticks", in_topic="/lf/lowstate"),
        Input(TOPIC, "/wirelesscontroller", "sticks and keys"),
        Input(SERVICE, "/api/rm_con", "remote control (unconfirmed)"),
    )),
    InputGroup("Space", FINDINGS, (
        Input(TOPIC, "/point_in_map", "mapping point cloud"),
        Input(TOPIC, "/lio_sam_ros2/deskew/cloud_deskewed", "lidar cloud"),
        Input(TOPIC, "/utlidar/range_info", "lidar range (unconfirmed)"),
        Input(SERVICE, "/api/slam_operate", "mapping control"),
    )),
    InputGroup("Outputs", VOICE, (
        Input(SERVICE, "/api/voice", "speaker, speech, light strip"),
        Input(GETTER, "volume", "speaker volume"),
        Input(OUTPUT, "light strip", "colour: set only", through_service="/api/voice",
              reach="set_led (robot_commands.py)"),
    )),
)
