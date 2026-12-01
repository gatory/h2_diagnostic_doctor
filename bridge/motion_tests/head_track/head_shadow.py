"""Head tracking, part 2, SHADOW MODE (runs on the host): print the head targets we WOULD command. Moves nothing.

Sends NOTHING to the robot: no rt/lowcmd, no service calls, no mode release. With an interface it only
subscribes to rt/lowstate (read-only) to get the head's real angles; the robot can stay in any mode.

    uv run python motion_tests/head_track/head_shadow.py eth10     # from bridge/: real head angles from the robot
    uv run python motion_tests/head_track/head_shadow.py           # no robot: pretends the head is at 0, 0

What to check (the point of shadow mode): stand to the camera's RIGHT and the line must say yaw ... RIGHT;
to its LEFT -> LEFT; crouch -> pitch ... DOWN. If a direction is reversed, flip YAW_SIGN or PITCH_SIGN in
tracking.py. Since the head doesn't move here, the target stays one fixed step away (it doesn't run off).

Receives detect_person.py's messages on UDP 127.0.0.1:5600 (it runs in the container).
"""

import argparse
import json
import socket
import time

import tracking
from tracking import HEAD_PITCH, HEAD_YAW

PRINT_EVERY_S = 0.2


class HeadAngles:
    """The head's current angles: from rt/lowstate (read-only) with an interface, else fixed at HOME."""

    def __init__(self, interface):
        self.angles = dict(tracking.HOME)
        self.at = None  # when rt/lowstate last arrived (None without a robot)
        if interface is None:
            return
        from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_

        ChannelFactoryInitialize(0, interface)
        self.sub = ChannelSubscriber("rt/lowstate", LowState_)
        self.sub.Init(self._on_state, 1)

    def _on_state(self, msg):
        self.angles = {HEAD_PITCH: msg.motor_state[HEAD_PITCH].q, HEAD_YAW: msg.motor_state[HEAD_YAW].q}
        self.at = time.monotonic()

    def status(self, now):
        if self.at is None:
            return "head: assumed 0,0 (no robot)" if not hasattr(self, "sub") else "head: NO rt/lowstate yet"
        age = now - self.at
        return "head: live" if age < 0.5 else f"head: rt/lowstate STALE ({age:.1f} s)"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("interface", nargs="?", default=None, help="robot network interface, e.g. eth10 (optional)")
    parser.add_argument("--udp", default="127.0.0.1:5600", help="where detections arrive (default: %(default)s)")
    args = parser.parse_args()

    host, port = args.udp.rsplit(":", 1)
    inbox = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    inbox.bind((host, int(port)))
    inbox.setblocking(False)
    head = HeadAngles(args.interface)

    for slot, name in ((HEAD_YAW, "yaw"), (HEAD_PITCH, "pitch")):
        low, high = tracking.limits(slot)
        stop_low, stop_high = tracking.hard_limits(slot)
        print(f"{name}: hard stops {stop_low:+.3f}..{stop_high:+.3f}, targets {low:+.3f}..{high:+.3f} rad, gain {tracking.GAIN[slot]}, sign {tracking.YAW_SIGN if slot == HEAD_YAW else tracking.PITCH_SIGN:+d}")
    print(f"SHADOW MODE: nothing is sent to the robot. Listening on udp://{args.udp}. Ctrl-C to stop.\n")

    detection, detection_at, last_person_at = None, 0.0, None
    next_print = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            while True:  # keep only the newest message
                try:
                    data, _ = inbox.recvfrom(4096)
                except BlockingIOError:
                    break
                detection, detection_at = json.loads(data), now
                if detection.get("person"):
                    last_person_at = now
            if now >= next_print:
                current = dict(head.angles)
                targets, reason = tracking.decide(now, detection, detection_at, last_person_at, current)
                if (detection and tracking.valid_detection(detection)
                        and now - detection_at <= tracking.STALE_S):
                    seen = f"person ex {detection['ex']:+.2f} ey {detection['ey']:+.2f}"
                else:
                    seen = "no person         "
                parts = []
                for slot, name in ((HEAD_YAW, "yaw"), (HEAD_PITCH, "pitch")):
                    if targets is None:  # STOP: the gantry script would go soft here
                        parts.append(f"{name} {current[slot]:+.3f} -> STOP      ")
                        continue
                    word = tracking.describe(slot, current[slot], targets[slot])
                    parts.append(f"{name} {current[slot]:+.3f} -> {targets[slot]:+.3f} {word:5s}")
                print(f"{seen} | {' | '.join(parts)} | {reason} | {head.status(now)}")
                next_print = now + PRINT_EVERY_S
            time.sleep(0.01)
    except KeyboardInterrupt:
        print("\nStopped. Nothing was sent to the robot.")


if __name__ == "__main__":
    main()
