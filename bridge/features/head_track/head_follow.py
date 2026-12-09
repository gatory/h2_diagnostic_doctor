"""Head tracking, GANTRY TEST: the head follows the person that detect_person.py sees. Ctrl-C stops it at once.

    uv run python features/head_track/head_follow.py eth10                  # from bridge/, robot on the gantry
    uv run python features/head_track/head_follow.py eth10 --gain-scale 1 --max-speed 0.4   # full (after calm runs)
    uv run python features/head_track/head_follow.py --dry-run              # no robot: print what it would send

    ┌──────────────────────────────────────────────────────────────────────────┐
    │  Ctrl-C AT ANY TIME = STOP. The head goes soft (no stiffness) at once,     │
    │  every motor stays in damping, and the script exits. A second Ctrl-C     │
    │  exits immediately.                                                        │
    └──────────────────────────────────────────────────────────────────────────┘

WHAT IT DOES TO THE ROBOT (read this before running): the same as head_lowcmd.py, whose HeadTest it uses.
- It RELEASES Unitree's motion control (MotionSwitcherClient.ReleaseMode): nothing balances the robot.
  The robot must hang from the gantry with its feet clear, or be fully supported.
- Every motor except the head is held in DAMPING only (stiffness 0). Slots 31-34 stay disabled.
- The head eases its stiffness in where it already is (2 s), holds still (3 s), then follows the targets
  from tracking.py: at most --max-speed (0.2 rad/s by default, never above 0.4), never beyond yaw ±0.52 / pitch ±0.17 rad (the test range), which
  sits inside the hard stops (the tighter of the spec and our measured stops) minus 0.15 rad.
- It stops by itself (head soft, damping) if rt/lowstate goes quiet for 0.1 s, a head motor reports an
  error bit, the head ends up outside head_lowcmd.py's range or beyond the measured stops, or a command
  would leave the allowed range (it can't, by construction; this is the last check before sending).
- It won't start if the head rests outside the test range: bring the head near the middle first.
- No person seen: holds. Nobody for 3 s: goes back to the centre. Detector stopped (no message for 0.5 s): holds.
- At the end it asks before giving control back to Unitree's mode.

Needs detect_person.py running (in the container) and sending to UDP 127.0.0.1:5600. Test script, not part
of the read-only h2_bridge diagnostics, never imported by it.
"""

import argparse
import json
import signal
import socket
import sys
import time
from pathlib import Path

import tracking
from tracking import HEAD_PITCH, HEAD_YAW

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "motion_tests"))  # bridge/motion_tests/, for head_lowcmd
from head_lowcmd import CONTROL_DT, EASE_IN_S, HEAD_KP, STOP_DAMPING_S, HeadTest  # noqa: E402

HOLD_S = 3.0  # after the ease-in, hold still this long before tracking starts
PRINT_EVERY_S = 0.5


class Detections:
    """The newest message from detect_person.py (UDP), plus when it came and when a person was last seen."""

    def __init__(self, address):
        host, port = address.rsplit(":", 1)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, int(port)))
        self.sock.setblocking(False)
        self.latest, self.at, self.person_at = None, 0.0, None

    def poll(self, now):
        """Read everything waiting, keep the newest. True if a new message came."""
        new = False
        while True:
            try:
                data, _ = self.sock.recvfrom(4096)
            except BlockingIOError:
                return new
            try:
                message = json.loads(data)
            except ValueError:
                continue  # not JSON: ignore it
            if not isinstance(message, dict):
                continue
            self.latest, self.at, new = message, now, True
            if tracking.valid_detection(message):
                self.person_at = now


def in_allowed_range(command):
    """True if every commanded angle is inside tracking.limits() (the last check before anything is sent)."""
    for slot in (HEAD_PITCH, HEAD_YAW):
        low, high = tracking.limits(slot)
        if not low - 1e-9 <= command[slot] <= high + 1e-9:
            return False
    return True


def follow(robot, detections, gain_scale, stop):
    """The control loop: ease in, hold, track. Returns why it stopped. `robot` is a HeadTest or None (dry run)."""
    def measured():
        if robot is None:  # dry run: pretend the head is exactly where it was commanded
            return dict(command)
        ms = robot.state.motor_state
        return {HEAD_PITCH: ms[HEAD_PITCH].q, HEAD_YAW: ms[HEAD_YAW].q}

    if robot is None:
        command = dict(tracking.HOME)  # dry run: the pretend head starts in the middle
    else:
        command = measured()  # begin exactly where the head is
    targets = dict(command)
    reason = "easing in"
    t0 = time.monotonic()
    next_tick, next_print = t0, t0
    while True:
        now = time.monotonic()
        t = now - t0
        if stop["why"]:
            return stop["why"]
        if robot is not None:
            problem = robot.problem()
            if problem:
                return problem
        current = measured()
        beyond = [s for s in current if tracking.outside_stops(s, current[s])]
        if beyond:
            return "head beyond its measured stops"

        new = detections.poll(now)
        tracking_now = t >= EASE_IN_S + HOLD_S
        if not tracking_now:
            reason = "easing in" if t < EASE_IN_S else f"holding, tracking in {EASE_IN_S + HOLD_S - t:.1f} s"
        elif new or now - detections.at > tracking.STALE_S:
            # A new detection sets new targets from where the head is now; with no new detection for
            # STALE_S, decide() says hold (so a stalled detector never keeps the head moving).
            decided, reason = tracking.decide(now, detections.latest, detections.at, detections.person_at,
                                              current, gain_scale)
            if decided is None:
                return reason
            targets = decided

        for slot in (HEAD_PITCH, HEAD_YAW):
            command[slot] = tracking.step_toward(command[slot], targets[slot], CONTROL_DT)
        if not in_allowed_range(command):
            return "a command would leave the allowed range (bug: it should be impossible)"
        kp = HEAD_KP * min(1.0, t / EASE_IN_S)  # stiffness eases in, so the head never jumps
        if robot is not None:
            robot.send((command[HEAD_PITCH], command[HEAD_YAW]), kp)

        if now >= next_print:
            det = detections.latest if now - detections.at <= tracking.STALE_S else None
            seen = (f"person ex {det['ex']:+.2f} ey {det['ey']:+.2f}" if det and tracking.valid_detection(det)
                    else "no person         ")
            actual = "" if robot is None else (f"  actual yaw {current[HEAD_YAW]:+.3f} "
                                              f"pitch {current[HEAD_PITCH]:+.3f}")
            print(f"{t:6.1f} s  {seen} | command yaw {command[HEAD_YAW]:+.3f} pitch {command[HEAD_PITCH]:+.3f}"
                  f"{actual} | {reason}   (Ctrl-C = stop)")
            next_print = now + PRINT_EVERY_S
        next_tick += CONTROL_DT
        time.sleep(max(0.0, next_tick - time.monotonic()))


def stop_and_restore(robot, why):
    """Head soft, every motor damping for STOP_DAMPING_S, then ask before giving control back (as head_lowcmd.py)."""
    print(f"\nSTOP ({why}): head soft, all motors in damping.")
    ms = robot.state.motor_state
    hold = (ms[HEAD_PITCH].q, ms[HEAD_YAW].q)
    end = time.monotonic() + STOP_DAMPING_S
    while time.monotonic() < end:
        robot.send(hold, 0.0)
        time.sleep(CONTROL_DT)
    signal.signal(signal.SIGINT, signal.default_int_handler)

    print(f"Unitree's motion control is still RELEASED (it was '{robot.released_mode}').")
    print("The robot must stay supported until it's restored.")
    try:
        answer = input(f"Type 'restore' + Enter to give control back to '{robot.released_mode}' now, "
                       "or just Enter to leave it released: ")
    except (KeyboardInterrupt, EOFError):
        answer = ""
    if answer.strip() == "restore" and robot.released_mode:
        code, _ = robot.msc.SelectMode(robot.released_mode)
        print("Restored." if code == 0 else f"SelectMode returned {code}: restore it from the remote/app.")
    else:
        print("Left released: restore it from the remote/app when the robot is ready.")


def main():
    parser = argparse.ArgumentParser(description="The head follows a person (gantry only). Ctrl-C stops it at once.")
    parser.add_argument("interface", nargs="?", help="network interface to the robot, e.g. eth10")
    parser.add_argument("--dry-run", action="store_true", help="no robot: run the loop and print what it would send")
    parser.add_argument("--gain-scale", type=float, default=0.5, metavar="X",
                        help="reaction strength, 0 < X <= 1 (default: %(default)s for the first runs)")
    parser.add_argument("--max-speed", type=float, default=0.2, metavar="RAD_S",
                        help=f"fastest head movement in rad/s, at most {tracking.MAX_SPEED} "
                             "(default: %(default)s for the first runs)")
    parser.add_argument("--udp", default="127.0.0.1:5600", help="where detections arrive (default: %(default)s)")
    args = parser.parse_args()
    if not 0 < args.gain_scale <= 1:
        parser.error("--gain-scale must be above 0 and at most 1")
    if not 0 < args.max_speed <= tracking.MAX_SPEED:
        parser.error(f"--max-speed must be above 0 and at most {tracking.MAX_SPEED}")
    tracking.MAX_SPEED = args.max_speed  # step_toward() reads it on every call
    if not args.dry_run and not args.interface:
        parser.error("give the network interface (e.g. eth10), or --dry-run")

    for slot, name in ((HEAD_YAW, "yaw"), (HEAD_PITCH, "pitch")):
        low, high = tracking.limits(slot)
        print(f"{name}: commands limited to {low:+.3f}..{high:+.3f} rad, at most {tracking.MAX_SPEED} rad/s")
    detections = Detections(args.udp)
    stop = {"why": None}

    if args.dry_run:
        print(f"DRY RUN: no robot, nothing sent. Gain scale {args.gain_scale}. The pretend head follows its "
              "commands but the camera doesn't move, so a steady offset walks it to the range edge. Ctrl-C to stop.")
        signal.signal(signal.SIGINT, lambda *_: stop.update(why="Ctrl-C"))
        print(f"\nStopped: {follow(None, detections, args.gain_scale, stop)}. Nothing was sent.")
        return 0

    print(__doc__.split("WHAT IT DOES")[0].split("\n\n", 1)[1])
    print("This RELEASES Unitree's motion control: the robot will NOT balance.")
    print("  - The robot hangs from the gantry with its feet clear (or is fully supported).")
    print("  - Someone is at the e-stop. detect_person.py is running.")
    try:
        if input("Type 'follow' + Enter to start (anything else quits): ").strip() != "follow":
            print("Not started. Nothing was sent.")
            return 0
    except (KeyboardInterrupt, EOFError):
        print("\nNot started. Nothing was sent.")
        return 0

    robot = HeadTest(args.interface)
    if not robot.wait_for_state():
        print("No rt/lowstate received: check the interface. Nothing was sent.")
        return 1
    if robot.problem():
        print(f"Not starting: {robot.problem()}. Nothing was sent.")
        return 1
    ms = robot.state.motor_state
    start = {HEAD_PITCH: ms[HEAD_PITCH].q, HEAD_YAW: ms[HEAD_YAW].q}
    if not in_allowed_range(start):
        print(f"Not starting: the head rests at yaw {start[HEAD_YAW]:+.3f}, pitch {start[HEAD_PITCH]:+.3f}, "
              "outside the test range. Bring it near the middle first. Nothing was sent.")
        return 1

    robot.release_unitree_control()

    def on_ctrl_c(signum, frame):
        if stop["why"]:  # second Ctrl-C: one soft command (head kp 0, all damping), then out at once
            try:
                s = robot.state.motor_state
                robot.send((s[HEAD_PITCH].q, s[HEAD_YAW].q), 0.0)
            finally:
                print("\nSecond Ctrl-C: sent head soft + damping, exiting now.")
                raise SystemExit(2)
        stop["why"] = "Ctrl-C"

    signal.signal(signal.SIGINT, on_ctrl_c)
    print(f"Head starts at yaw {start[HEAD_YAW]:+.3f}, pitch {start[HEAD_PITCH]:+.3f} rad. "
          f"Gain scale {args.gain_scale}.  >>> Ctrl-C = STOP <<<")
    why = follow(robot, detections, args.gain_scale, stop)
    stop_and_restore(robot, why)
    return 0 if why == "Ctrl-C" else 2


if __name__ == "__main__":
    sys.exit(main())
