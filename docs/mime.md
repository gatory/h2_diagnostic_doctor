# Mime: the robot's arm copies yours

Goal (2026-12-09): the H2 copies a person's movements. Scoped to **one arm** (the left), then its hand.
The whole body is out of scope: copying leg angles makes a humanoid fall; that needs a learned balance
policy or Unitree's own mimic modes.

Built in steps, and nothing moves the robot until a person has watched the motion on screen:

| Step | What | Moves the robot? | State |
|---|---|---|---|
| 1 | **Simulated arm**: the dashboard tracks you with the computer's webcam and the 3D H2's left arm copies yours, tagged "Simulation" | no | built 2026-12-14 (branch `feat/mimie-ghost`), untested by the user |
| 2 | Record, review, play: save a motion as a clip, scrub it before anything is sent | no | planned |
| 3 | The real hand first (no balance involved), `bridge/features/mime/` | yes, gantry | planned |
| 4 | The real arm, through `arm_sdk` (Unitree's controller keeps balance), an approved clip first | yes, gantry | planned |

Steps 3 and 4 follow the write rule in CLAUDE.md: movement only where a feature needs it, with every
safeguard (stops on Ctrl-C and on stale tracking, clamps inside `robot/joints.py` limits, gantry first).

## Terms

- **Landmark**: one point of the body that the tracker finds in the picture (a shoulder, an elbow, a
  wrist), with a 3D position in metres around the hips.
- **MediaPipe Pose**: Google's body tracker. It runs in the browser (WebAssembly + the GPU), on the
  webcam's pictures, and gives 33 landmarks about 30 times a second. Nothing leaves the computer.
- **Torso frame**: directions measured from the chest instead of from the camera: forward, left, up.
  The robot's URDF uses the same three (x forward, y left, z up), so a direction in your torso frame
  can be compared with the same direction on the robot, wherever you stand.
- **Retargeting**: turning your arm's pose into the robot's joint angles. Different arm lengths and
  joints, so it copies *directions* (where the upper arm and forearm point), not positions.
- **Forward kinematics (FK)**: from joint angles to where the arm points; computed from the URDF's own
  joints (their offsets and axes), the same numbers that draw the 3D robot.
- **Solver**: finds the angles whose FK points the arm like yours: it starts from the last frame's
  angles and nudges them a few times per frame until the directions match (damped least squares).
  Every angle stays inside the joint's limits.
- **Clamped**: the angle you'd need is outside the robot's limit, so the arm stops at the limit;
  marked "at limit" next to the number (a neutral mark: green/amber/red are checkup's).
- **Simulation** (the tag): while Mime tracks you, the 3D robot's own left arm shows *your* arm, not
  the robot's; the rest of the body still shows the real robot (telemetry). A "SIMULATION" tag on the
  robot view ("Left arm: copying you (Mime)") and next to "Live" in the bottom bar says so. When Mime
  stops (webcam off, or another layout), the arm shows the real robot again.

## Step 1: the simulated arm

Decisions (2026-12-14):

- **Which arm:** the robot's left.
- **Who drives it:** by default **your left arm** drives the robot's left arm: it holds its arm the way
  you hold yours (raise your left arm, it raises its left arm). The **Mirror** switch makes it move like
  your reflection instead: **your right arm** drives its left arm, reflected (raise your right arm, it
  raises its left, the one on that side when it faces you).
- **Camera:** the webcam of the computer showing the dashboard; the tracking runs in the browser.
  The bridge and the robot are not involved: it works with the bridge off.
- **Joints:** the four arm joints (shoulder pitch, roll, yaw, elbow). The three wrist joints stay at 0:
  the body tracker's hand points are too rough for them; the hand tracker comes with the hand (step 3).

How it works, for one webcam picture:

1. MediaPipe gives the landmarks in metres (`worldLandmarks`). Mime assumes you face the camera:
   in the webcam's own (unflipped) picture your left shoulder is then on the right. When the tracker
   puts it on the left it has taken you for someone seen from behind and swapped left and right (it
   flips between the two from frame to frame when the face is unclear), so the sides are swapped back.
2. Your torso frame from your shoulders and hips: up = hips' middle -> shoulders' middle, left = right
   shoulder -> left shoulder, forward = left x up.
3. Your upper arm (shoulder -> elbow) and forearm (elbow -> wrist) as directions in that frame. With
   Mirror, the right arm's, with left and right swapped.
4. The solver finds the four angles that point the robot's upper arm and forearm the same way, from
   the robot's own joints (read from the loaded URDF, so they can't drift from the model).
   Before the solver, the two directions are smoothed (a one-euro filter: steady when you hold still,
   quick when you move; the pane's **Smoothing** slider sets how steady, 0.6 by default). The tracker's
   wobble is mostly in depth, and near a straight elbow a small wobble means a big shoulder yaw, so it
   is filtered before it reaches the solver. The solver restarts from typical poses only when the fit
   is more than ~5 degrees off, and a restart must win by ~2 degrees: otherwise it could hop between
   two arm poses that point the same way (a snap on screen).
5. Smoothed once more, lightly, then the 3D arm is
   posed and the numbers shown.

A landmark the tracker isn't sure about (hidden behind you, out of the picture) freezes the arm
instead of guessing; the pane says why.

Two things about the H2's arm that show in the numbers:

- `L_elbow` 0 is a right angle (forearm forward); about +1.5 rad is straight, and -0.99 rad is fully
  bent. So a hanging arm reads about 85-90 degrees, not 0.
- With the elbow straight, the shoulder's yaw only spins the arm about itself, which the directions
  can't see. The solver pulls it gently toward 0 there (`YAW_PULL`), otherwise it drifts.

### Use it

1. `npm run dev` in `dashboard/`, open it on **this computer** (`localhost`): browsers only allow the
   webcam on `localhost` or https.
2. Bottom bar, **Mime**. Turn the webcam on, allow the browser to use it.
3. Stand back until your shoulders, hips and arm are in the picture; face the camera.
4. The 3D robot's left arm moves with yours, tagged Simulation; the pane shows the angles.

The tracker's model (`pose_landmarker_full.task`, about 9 MB) loads from Google's model storage the
first time, unless `npm run models` has put a copy in `dashboard/public/mediapipe/` (gitignored):
with that, Mime needs no internet.

### Tested so far (2026-12-14, by Claude, no person)

- The math, against the URDF's arm numbers: 300 random arm poses solved from a cold start (all but
  one within 3 degrees), and a moving arm followed to within 0.004.
- In headless Chromium with a fake webcam: the webcam starts, MediaPipe loads (GPU) and runs, the
  pane says why it holds still ("no person in the picture").
- End to end, with a video of the 3D H2 itself as the "person". MediaPipe flipped the robot's left and
  right from frame to frame (its blank face): the reason for the face-the-camera rule above. With the
  rule, the arm out to the side came out right with Mirror off and on. The arm pointing forward (filmed
  24 degrees off to one side) came out as out to the side: depth from one camera is the weak axis.
- **Still to check with a real person:** raise your left arm with Mirror off: the 3D robot's left arm
  (on the right of the screen when it faces you) should rise. Then point at the camera, the hardest pose.

### Open questions for step 1

- Latency, picture to 3D arm: expected 50-150 ms plus the smoothing; to measure.
- The Smoothing default (0.6) was tuned in simulation (2026-12-14: held-arm shake ~2 degrees, was ~7); to confirm with a person.
- How well an arm pointing at (or away from) the camera comes out: depth from one camera.
- Whether the shoulder's yaw is steady with a nearly straight elbow (there it can't be seen from
  directions alone; the solver holds the last value).
- Which mapping feels right in practice: own arm or mirror.

## Code

`dashboard/src/ui/mime/`:

- `MimePanel.tsx`: the pane: webcam (with a camera picker), landmarks drawn over it, Mirror, Smoothing, the angles.
- `poseTracker.ts`: MediaPipe Pose on a `<video>`, one result per new frame.
- `retarget.ts`: landmarks -> torso frame -> arm directions; the solver; the one-euro filter. Pure, no
  DOM.

`dashboard/src/robot/simArm.ts`: the joints Mime takes over (`SIM_JOINTS`) and the arm's chain for
the solver, read from the loaded URDF. `RobotScene.setSimulatedArm(q)` poses them (telemetry skips
them meanwhile); `null` gives them back. The tag: `SimulationTag` in `robot/RobotView.tsx`.
