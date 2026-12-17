# Backlog

Open work, for anyone looking for something to do. Last checked 2026-12-17.

Before you start on something, tell the others, so two people don't do the same. When it's done, delete it here. If it
taught you something, add it to the [journal](JOURNAL.md) or to [SENSORS.md](SENSORS.md).

## Good first tasks

None of these need the robot.

- [ ] **Fix an outdated comment.** `dashboard/src/ui/settings/settings.ts` says the port comes from `SERVER_DEFAULTS` in
  `constants.py`, which no longer exists. Find where the port is now, and correct the comment.
- [ ] **Remove or bring back `StatusBlock`.** It's commented out in `dashboard/src/ui/home/HomeOverlay.tsx`. Decide
  which, and do it.
- [ ] **Add the dashboard's first tests.** There are none. Set up Vitest, and start with functions that only calculate:
  `homeState()` and `followStep()`.
- [ ] **Add a linter**, for the bridge and the dashboard. Neither has one.
- [ ] **Add `--json` output** to `h2-doctor`, so other programs can use its results.
- [ ] **Check the light theme** in the Telemetry and Settings views.

## Needs time with the robot

Reading only, unless it says so. Go with someone who knows the robot.

- [ ] **Settle the unknown fields.** Telemetry's "Unknowns" section lists each one with a guess and a test. The first
  three steps fit in one recording: start cold, switch modes, plug in the charger.
- [ ] **Temperature limits for checkup.** Unitree gives none. Record a healthy robot working hard, and see how warm it
  gets.
- [ ] **Check which way the model leans.** Lean the robot on the gantry, and see if the 3D robot leans the same way.
- [ ] **Find the swapped finger joints.** Spread the fingers while recording, to see if `knuckle_swing` and
  `knuckle_bend` are the right way round.
- [ ] **Measure the remaining joint limits:** ankles, wrists, fingers. Measure the left knee and the right hip yaw again
  ([why](SENSORS.md#body-joints)).
- [ ] **Learn what a covered lens looks like.** Cover a camera, and watch `jpeg_kb` in the relay's numbers.
- [ ] **Try voice key mode.** Does the microphone work only after a button press?

## Bigger projects

Talk these through before you write code.

- [ ] **Joint tests.** Checkup would move a joint and judge how it responds. A person starts it from the dashboard, and
  holds a button on the remote while it runs. The safety design comes first, then the parts that don't move anything.
- [ ] **The Replays view.** It's a placeholder. The bridge needs a way to list recordings, and the dashboard a way to
  play them.
- [ ] **Hands on the 3D robot.** Their data already reaches the dashboard, but the 3D hands don't move.
- [ ] **A home for the dashboard.** Everyone runs it on their own computer today. It could be served from the Thor.
- [ ] **Share the bridge's results on DDS**, so the robot's other programs can use the mode and checkup's verdict.
- [ ] **People in the camera view.** Draw boxes around the people YOLO finds.
- [ ] **Find the lidar**, and what it takes to read it ([what we know](SENSORS.md#lidar-and-mapping)).
- [ ] **Where does a voice come from?** Find out if the 4 microphones can be read separately.

## In progress on a branch

Ask before you touch these.

| Branch | What it is | What's left |
|---|---|---|
| `feat/social_mode` | socialize mode: the robot notices people and talks with them | bring in `main` and merge; faster replies in long conversations and in Chinese; stop saving what people say before anyone outside the team uses it |
| `feat/mimie-ghost` | Mime: the 3D robot's arm copies yours, through a webcam | bring in `main`; try it with a real person; hands, then the real robot much later |
| `feat/command_key` | a password for the dashboard's commands | kept in case we need it |
