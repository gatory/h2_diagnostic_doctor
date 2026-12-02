"""FoxglovePublisher: SPIKE (Foxglove trial), the poll-loop consumer that streams to Foxglove.

Trying Foxglove as an alternative viewer. Runs next to SnapshotPublisher on the
same snapshot and verdicts, so both viewers show the same thing:

    h2-doctor server --foxglove replay FILE    then connect Foxglove to ws://localhost:8766

Two topics per poll:
- /joint_states: foxglove.JointStates for the 31 body joints, named like the
  URDF (dashboard/src/robot/jointNames.ts), so the 3D panel's URDF layer moves.
- /snapshot: the dashboard's own message (snapshot_message) as JSON, for plots
  and raw messages without a schema per field.

foxglove-sdk is only a dev dependency (not installed with the package), hence
the import inside __init__: without --foxglove nothing imports it. Must come after the builder and checkup in the consumer list.
"""

from h2_bridge.server.messages import snapshot_message

FOXGLOVE_PORT = 8766  # 8765 is our own server's


def urdf_joint_name(name):
    """Bridge joint name -> URDF joint name: "L_hip_roll" -> "left_hip_roll_joint" (as jointNames.ts)."""
    if name.startswith("L_"):
        name = "left_" + name[2:]
    elif name.startswith("R_"):
        name = "right_" + name[2:]
    return name + "_joint"


class FoxglovePublisher:
    """Poll-loop consumer: after every batch, log the snapshot to a Foxglove WebSocket server.

    Attributes
    ----------
    sent : int
        Polls logged so far, whether or not a Foxglove client was connected.
    """

    def __init__(self, builder, checkup, live, host="127.0.0.1", port=FOXGLOVE_PORT):
        import foxglove
        from foxglove.messages import JointState, JointStates, Timestamp

        self._log = foxglove.log
        self._Timestamp = Timestamp
        self._JointState = JointState
        self._JointStates = JointStates
        self.builder = builder
        self.checkup = checkup
        self.live = live
        self.server = foxglove.start_server(name="h2-doctor", host=host, port=port)
        self.sent = 0

    def add(self, messages, now):
        snap = self.builder.snapshot(now)
        if snap.body is not None:
            joints = [
                self._JointState(name=urdf_joint_name(j.name), position=j.q, velocity=j.dq, effort=j.tau)
                for j in snap.body.joints
                if j.q is not None  # NaN/inf from the robot: leave the joint where it was
            ]
            # wall-clock stamp, like the log time: with none (0 = 1970) the 3D panel drops the joint positions
            self._log("/joint_states", self._JointStates(timestamp=self._Timestamp.now(), joints=joints))
        self._log("/snapshot", snapshot_message(snap, self.checkup, self.live))
        self.sent += 1

    def close(self):
        self.server.stop()
