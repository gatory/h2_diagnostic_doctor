# Dashboard

The viewer half of the project. It runs on any computer and never imports from `bridge/`.
It shows the H2 as a 3D model, posed from the bridge's WebSocket server: the live robot
(`h2-doctor server live`) or a recording (`h2-doctor server replay [FILE]`).

**Stack:** React + TypeScript + Vite, Tailwind CSS v4 (styles as classes in the components), three.js + urdf-loader for the 3D view, Phosphor icons (`@phosphor-icons/react`).

## Run it

```bash
cd dashboard
npm install        # once
npm run dev        # http://localhost:5173
npm run build      # type-check (tsc) and build to dist/
npm run models     # optional: Mime's pose model (~9 MB) into public/mediapipe/, so Mime works offline
```

With data, from `bridge/` in another terminal: `uv run h2-doctor server replay` (the newest
recording) or `uv run h2-doctor server live`. Settings → Bridge says where the bridge runs:
**Robot** (the default, `ws://172.16.68.113:8765`; the IP can be edited) or **This computer**
(`ws://localhost:8765`, e.g. a local replay). The choice is remembered in the browser; the page retries
every 2 s. `?bridge=ws://<host>:<port>` in the page's URL overrides it.

The bottom bar picks a **layout**, each built for one question (`src/ui/layout/layouts.ts`):

| Layout | Question | Panes |
|---|---|---|
| Home | Is it OK? | the robot full screen, with its overlays |
| Diagnose | Something's wrong: what, and where? | Checkup beside the robot (its tags show where), Telemetry underneath |
| Drive | It's walking: what's ahead, is it still OK? | the cameras (left eye big), robot, Checkup |
| Cameras | Are the cameras working? | the cameras, Camera health (the relay's numbers + checkup's camera verdicts) |
| Features | Talk to it, set its light | Features beside the cameras and the robot |
| Mime | Does it copy my arm right? | the webcam (Mime) beside the robot, whose left arm copies yours, tagged Simulation (`docs/mime.md`) |
| Replays | What happened then? | robot, Replays, Telemetry |
| Settings | | slides in over the robot |

Drag the gaps between panes to resize (remembered per layout; double-click a gap to reset). Switching
layouts glides the views that stay and fades in the new ones. **Follow robot** (bottom right, on by
default): when the robot starts walking (W1/W2) the dashboard shows Drive with the left eye big, and goes
back when it stops; no other state change moves the layout. A clean tap of L1 / R1 / L2 / R2 on the
robot's controller shows that camera big in Cameras; the same tap again goes back.

The **Features** view sends commands (speaker volume, light strip colour; see `docs/voice.md`). It needs `server live` (any connected browser may send them; a replay takes none). There's no command key for now: it's kept on branch `feat/command_key`.

## Layout

```
src/
  main.tsx, App.tsx       page shell: layouts, theme (dark/light, remembered), the bridge client; every view
                          drawn once and placed over its pane (Pinned)
  index.css               colour tokens (dark default; data-theme="light" on <html>; --unknown = violet for
                          unconfirmed fields, not a verdict), the Tailwind theme
                          that turns them into classes (bg-panel, text-ok, ...), and the robot tags' placement
  bridge/protocol.ts      types of the server's messages (match bridge/src/h2_bridge/server/messages.py by hand)
  bridge/BridgeClient.ts  the WebSocket: newest snapshot only, reconnects, receivedHz()
  bridge/useBridge.ts     useBridgeClient(), useBridgeView() (panels: re-render at most every 250 ms)
  robot/RobotScene.ts     the 3D view: scene, camera, fly-in through fog, setPose(), setFindings(),
                          focusSubject()/unfocus(), setTheme(), fps
  robot/RobotView.tsx     React wrapper: passes pose (every message), findings, theme, panel state; Esc
  robot/findingTags.ts    checkup findings as tags on the body: findingAnchor() (subject -> joint/link)
  robot/jointNames.ts     urdfJointName(): bridge "L_hip_roll" -> URDF "left_hip_roll_joint"
  robot/backdrop.ts       studio wall + mirrored floor, dark and light palettes
  ui/home/                Home: homeState() (offline/connecting/waiting/preflight/pass/warn/fail),
                          FSMStateBlock (gear row from snapshot.fsm) + BatteryBlock (top left), Clock + ThemeToggle and
                          VerdictBanner (+ findings list) (top centre), RatesHud (top right), StatusBlock (off)
  ui/layout/              layouts.ts = the presets (which panes, how the screen is split; LAYOUTS, panesOf);
                          Workspace.tsx = draws them (react-resizable-panels: panes, splitters, sizes saved);
                          Pinned.tsx = useSlots() + Pinned: a view drawn once in App.tsx and placed over its
                          pane, so switching layouts never reloads the robot or empties a panel (glides on a
                          layout change); follow.ts = Follow robot (followStep: walking -> Drive and back)
  ui/mime/                MimePanel.tsx = the Mime view (webcam, switches, angles); poseTracker.ts = MediaPipe Pose
                          (loaded only when the webcam turns on); retarget.ts = landmarks -> torso frame -> the
                          arm's 4 angles (solver, one-euro filter), pure. robot/simArm.ts = the joints Mime takes over
  ui/cameras/             CameraHealthPanel.tsx = the Camera health view (snapshot.cameras + checkup's cameras rule);
                          cameras.ts = useCameras() (on, main; remembered), relayUrl(); CameraDeck.tsx = the
                          Cameras pane (chips, one big tile, thumbnails; streams only while on screen);
                          CameraTile.tsx = one MJPEG <img> from the relay; controllerTaps.ts = L1/R1/L2/R2 taps
  ui/<view>/<View>Panel.tsx one folder per view: telemetry/, replays/, checkup/, features/, settings/; all take
                          PanelProps ({ open: its pane is on screen, view }) and are rendered once in App.tsx
  ui/telemetry/           the Telemetry view: everything in the newest snapshot, drawn rather than listed.
                          TelemetryPanel.tsx (tiles: source, up time, battery, joints, topics; sticky section
                          links; redraws only while open), then one file per section: TopicsTable, JointsTable
                          (by limb), ImuTable (two levels), PowerCard (battery + main board), FsmCard (gear
                          row), HandsSection (a hand drawn finger by finger, built only while open),
                          UnknownsTable.
                          marks.tsx = the drawn marks (range dot, bars, sparkline, level, bit grid, tracks);
                          history.ts = the last 60 s of a few values, kept in the browser for the sparklines;
                          findingIndex.ts = checkup's findings by subject (every finding, worst colours the
                          row); unknowns.ts = fields whose meaning isn't confirmed, with a guess and a test.
                          Rule: marks are neutral; green/amber/red only from a checkup finding; violet "?"
                          (--unknown) marks an unconfirmed field and is not a verdict
  ui/checkup/             the Checkup view, from what the server already sends (checkup.now, worst, running_s,
                          preflight, findings): summary tiles, preflight bar, current findings grouped by rule
                          (RuleRow), and EpisodeLog: when each finding started and cleared since this page opened
                          (episodes.ts, pure, kept in the browser). words.ts = status and rule-id words.
                          No list of passing rules yet: the bridge doesn't send one
  ui/settings/            the Settings view: bridge address (AddressField: Robot / This computer, Thor IP;
                          settings.ts = useBridgeAddress(), the one way to change the bridge URL, called once in
                          App.tsx), theme, connection info; controls.tsx = shared Row and
                          Segmented
  ui/features/            the Features view: controls for bridge/features/, sent as commands through the bridge
                          (BridgeClient.send). VoiceSection (volume, light strip); useCommand.ts = one control's send + last reply; parts.tsx = layout
                          and ReplyLine. Values come from the snapshot's `controls`; greyed out with the reason
                          when commands aren't possible
  ui/replays/             placeholder (ComingSoon) until the bridge can list and play recordings
  ui/ComingSoon.tsx       placeholder body for a view that isn't built yet
  ui/BottomNav.tsx        connection, the layout buttons
  ui/Panel.tsx            the box a view's content sits in (fills its pane, scrolls); PanelProps
  ui/SidePanel.tsx        the card Settings slides in over the robot
  ui/styles.ts            class sets used in several places: STATUS_TEXT/EDGE/FILL, HUD_BOX
public/renders/
  h2_description/         H2.urdf + its .stl meshes (served at /renders/...); see docs/robot_models.md
```

## 3D view facts

- The URDF is Z-up, three.js is Y-up: the robot is rotated -90° about X, then lifted so its
  feet sit on the floor grid (y = 0).
- The camera looks at the robot's front (URDF +X). Drag to orbit, scroll to zoom, right-drag to pan.
- Home never judges values: pass/warn/fail and preflight come from checkup in each message
  (`checkup.now`, `checkup.preflight`); the UI only picks how to show them. "Bridge offline" greys
  the robot out and never looks like a robot fault.
- Joints are matched by name, never by slot: `urdfJointName()` turns the bridge's `L_hip_roll` into
  the URDF's `left_hip_roll_joint` (all 31 match). Poses go straight to the scene, not through React.
- Mesh loading is counted by hand, not with `LoadingManager.onLoad`: in dev, React mounts the
  view twice, three.js shares the in-flight downloads, and the second manager's `onLoad` fires
  before any mesh has arrived.
