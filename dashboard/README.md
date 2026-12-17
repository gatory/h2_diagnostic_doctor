# The dashboard

The web page that shows what the H2 is sensing and doing, and whether it's healthy. It runs on any computer, and gets
everything from the [bridge](../bridge/README.md): the live robot, or a recording.

- [Using it](#using-it): for everyone
- [Changing it](#changing-it): for people who work on its code

## Using it

Not installed yet? Follow [SETUP.md](../docs/SETUP.md) first. The examples here use its sample recording.

### The Home screen

![The Home screen: the 3D robot, the battery at 18% and one warning](../docs/images/dashboard_home.png)

| Where | What it tells you |
|---|---|
| Top left: `Z > D > R > W1 W2` | the robot's mode: Zero torque, Damp, Ready, Walk 1, Walk 2. Red means unknown: hover over it to see why |
| Next to it | the battery. Hover over it for details |
| Top centre | the health check's result. For the first 10 seconds it says "Preflight", while it collects data |
| Top right | how fast data arrives. With a healthy robot, Bridge is near 30 and LowState near 20 |
| Middle | the robot in its current pose. Drag to turn it, scroll to zoom |
| Bottom | the connection on the left, then the layouts |

### What the colours mean

| You see | It means |
|---|---|
| Green | the check passed |
| Amber | a warning: look at it before you go on |
| Red | a failed check, or no connection |
| Violet `?` | we don't know for sure what this value means. It's not a problem with the robot |
| Grey robot | no connection. The pose is old |

The dashboard never decides by itself that something is wrong. Every warning comes from the bridge's health checks.

### Which layout to use

The buttons at the bottom each answer a question:

| Layout | Question | Shows |
|---|---|---|
| **Home** | Is it OK? | the robot, full screen |
| **Diagnose** | Something's wrong: what, and where? | all the numbers, the robot, and the health check |
| **Drive** | It's walking: what's ahead, is it still OK? | the cameras, the robot, and the health check |
| **Cameras** | Are the cameras working? | the pictures, and their health |
| **Features** | | the speaker's volume and the light strip, next to the cameras and the robot |
| **Replays** | What happened then? | not finished yet |
| **Settings** | | which bridge to connect to, and the theme |

- Drag the gaps between the panes to resize them. Double-click a gap to reset it.
- **Follow robot** (bottom right) switches to Drive when the robot starts walking, and back when it stops. Click it to
  turn it off.
- Tapping L1, R1, L2 or R2 on the robot's remote shows one camera big in Cameras. The same tap again goes back.
- Features only works with the live robot, not with a recording.

### Try it: find out what's wrong

Play the sample recording, then:

1. **Home** says "1 warning". Click it to read it: the battery, "charge 18%".
2. Open **Diagnose**. Checkup, on the right, shows the same warning and when it started.
3. In **Telemetry**, on the left, click **Battery** to see the numbers behind it.

You'll always go the same way: is something wrong, what is it, and which numbers show it? If a problem belongs to a joint,
a tag on the 3D robot points at it. Click the tag to zoom in, and press Esc to go back.

Want to know how that 18% got from the robot to your screen? The
[bridge guide](../bridge/README.md#follow-one-number) follows it through the code.

## Changing it

**Built with** React, TypeScript and Vite, Tailwind CSS v4 (styles as classes in the components), three.js and
urdf-loader for the 3D view, and Phosphor icons (`@phosphor-icons/react`). It never imports from `bridge/`.

```bash
npm ci             # once
npm run dev        # http://localhost:5173, updates as you edit
npm run build      # checks the types and builds to dist/: run it before you share a change
```

There are no tests or linter yet.

**Which bridge it connects to:** Settings offers **Robot** (the default; its address can be edited) and **This
computer** (`ws://localhost:8765`). The browser remembers the choice, and tries again every 2 s. `?bridge=ws://<host>:<port>`
in the page's address wins over both.

**Commands:** Features sends the volume and light strip colour through the bridge, and any connected browser may do so. A
password for that is on branch `feat/command_key`. Background: [VOICE.md](../docs/VOICE.md).

**Layouts** are plain data in `src/ui/layout/layouts.ts`.

### Code layout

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
  h2_description/         H2.urdf + its .stl meshes (served at /renders/...); see docs/ROBOT_MODELS.md
```

### 3D view facts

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
