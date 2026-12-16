// The messages the bridge's WebSocket server sends (bridge/src/h2_bridge/server/messages.py).
// Hand-written to match it: the dashboard never imports from bridge/. Every part of the
// snapshot is typed in detail (body, IMUs, hands, battery, board, FSM, topics) and so is checkup.
// Every number can be null: NaN/inf from the robot arrive as null.

/** Bump together with PROTOCOL in messages.py. A message with another protocol is ignored. */
export const PROTOCOL = 1

export type Status = 'pass' | 'warn' | 'fail' | 'no data'

export type Imu = {
  rpy: (number | null)[] // rad
  gyro: (number | null)[] // rad/s
  accel: (number | null)[] // m/s²
  temperature: number // unit unconfirmed
}

export type Joint = {
  slot: number
  name: string // bridge name, e.g. "L_hip_roll" (urdfJointName() maps it onto the URDF)
  q: number | null // rad
  dq: number | null
  tau: number | null
  temperatures: number[] // meaning unconfirmed
  mode: number
  motorstate: number // error bits; 0 when healthy
  lower: number // rad, robot/joints.py
  upper: number
}

export type Body = {
  joints: Joint[] // slots 0..30 in order
  imu: Imu // pelvis
  mode_machine: number
  mode_pr: number // 0 PR, 1 AB (ankle and waist q aren't angles in AB)
  tick: number
}

export type TopicStatus = {
  name: string
  expected_hz: number | null
  hz: number | null // over the last 2 s; 0 if silent
  avg_hz: number | null
  count: number
  age_s: number | null // since the newest message; null before the first
  dropped: number | null // null on a replay
}

export type Battery = {
  soc: number // %
  soh: number // %
  volts: number | null
  current: number // probably mA, unconfirmed
  cells: number[]
  temperatures: number[]
  cycle: number
  state: number[]
  version: string
}

export type Finding = {
  rule: string // e.g. "joint_limits"
  subject: string // e.g. "L_knee", "rt/lf/bmsstate"
  status: Status
  message: string
  value: number | null
  limit: number | null
  since: number | null // the source's clock
}

/** One Dex5 hand motor (snapshot.py HandMotor). */
export type HandMotor = {
  slot: number
  name: string
  q: number | null // rad
  dq: number | null
  tau: number | null
  temperature: number | null // null for the position-only thumb slots
  mode: number
  motorstate: number
  lower: number // rad, the spec range (robot/joints.py)
  upper: number
}

/** One hand's state, rt/dex5/<side>/state (snapshot.py Hand). */
export type Hand = {
  side: string // "left" / "right"
  motors: HandMotor[] // slots 0..19 in order
  pad_max: (number | null)[] // the highest reading of each of the 16 pressure pads
  error: number[] // [0, 0] on a healthy hand
  power_v: number | null
  power_a: number | null
  system_v: number | null
  imu: Imu
}

/** rt/lf/mainboardstate (snapshot.py Board). Which parts the temperatures are, and the rest: unknown. */
export type Board = {
  temperatures: number[]
  fans: number[] // raw, meaning unknown
  state: number[] // raw, meaning unknown
  value: (number | null)[] // raw, meaning unknown
}

/** The robot's FSM state: the live source's FSM poller's newest answer (snapshot.py Fsm). */
export type Fsm = {
  fsm_id: number | null // null when the robot didn't answer
  name: string | null // the robot's own name for it, e.g. "FixStand"
  gear: string | null // "zero_torque" | "damp" | "ready" | "walk1" | "walk2", or null for any other state
  answered: boolean
  code: number // 0, or the RPC error (3102 = no walking controller listening, 3104 = no answer)
  age_s: number | null // since that answer, on the source's clock: grows if the poller stops
}

/** The hand-held controller, from rt/lf/lowstate's wireless_remote (robot/remote.py Remote). */
export type Remote = {
  connected: boolean // false while no controller sends
  buttons: string[] // held now, e.g. ["L1"]; names as in remote.py BUTTONS ("R1", "L1", "start", ..., "left")
  lx: number | null // sticks, -1 .. 1
  rx: number | null
  ry: number | null
  l2: number | null // reads 0 on our robot even with L2 held (the button is in `buttons`)
  ly: number | null
}

/** One camera as the camera relay measured it (snapshot.py CameraHealth). Facts; checkup's `cameras` rule judges. */
export type CameraHealth = {
  name: string // the relay's path: "head/0" (left eye), "head/1", "wrist/0" (left wrist), "wrist/1"
  label: string // "left eye"
  ok: boolean // pictures arrived
  fps: number | null
  requested_fps: number | null // head 30, wrist 15
  width: number | null
  height: number | null
  frozen: boolean // identical pictures
  jpeg_kb: number | null // not judged yet
  watched: boolean // live numbers from a viewer's stream, not a check
  error: string | null
  age_s: number | null // since it was measured
}

/** The camera poller's newest message (snapshot.py Cameras): only with `server live --relay`. */
export type Cameras = {
  reachable: boolean
  error: string | null // why the relay couldn't be asked
  cameras: CameraHealth[] // a camera not checked yet is left out
  age_s: number // since this message: grows if the poller stops
}

/** How loud the robot's microphone is (parts_reader/microphone.py): only with `server live --microphone`. Never the sound. */
export type Microphone = {
  listening: boolean // the bridge could join the stream
  packets: number // since the message before; 0: switched off (close interaction mode) or broken
  level: number | null // the loudest packet, dBFS (0 = loudest possible, speech about -35)
  error: string | null // why it couldn't listen
  age_s: number // since this message: grows if the poller stops
}

export type Snapshot = {
  topics: Record<string, TopicStatus>
  body: Body | null // null before the first message
  torso_imu: Imu | null
  hands: { left: Hand | null; right: Hand | null } // null before that hand's first message
  battery: Battery | null
  board: Board | null
  fsm?: Fsm | null // null before the first answer; missing from bridges older than the FSM poller
  remote?: Remote | null // null before the first rt/lf/lowstate; missing from older bridges
  cameras?: Cameras | null // null without --relay (and before its first answer); missing from older bridges
  microphone?: Microphone | null // null without --microphone; missing from older bridges
  bad: string[] // topics whose newest message had an unexpected shape
}

/** The Features tab's controls: CommandDesk.state() in bridge/src/h2_bridge/server/commands.py. */
export type Controls = {
  enabled: boolean // commands accepted: a live bridge (false on a replay)
  off_reason: string | null // why not, in words
  busy: number // commands waiting or running on the bridge
  volume: { value: number | null; code: number; age_s: number | null } | null // asked every 2 s; value = last good
  led: number[] | null // [r, g, b] last set through the bridge (the robot can't be asked)
}

export type SnapshotMessage = {
  type: 'snapshot'
  protocol: number
  source: 'live' | 'replay'
  t: number | null
  snapshot: Snapshot
  checkup: {
    now: Status // worst finding counting right now ("pass" if none)
    worst: Status // worst of the whole run
    running_s: number | null // how long checkup has judged, on the source's clock
    preflight_s: number // how long before its verdict counts (PREFLIGHT_S in checkup/limits.py)
    preflight: boolean // still in preflight: show progress, not a verdict
    findings: Finding[] // worst first
  }
  controls?: Controls | null // null on a bridge without commands; missing from older bridges
}

/** The commands the bridge accepts (robot_commands.COMMANDS), with their arguments. */
export type CommandArgs = {
  set_volume: { volume: number } // 0-100
  set_led: { r: number; g: number; b: number } // 0-255 each
}
export type CommandName = keyof CommandArgs

/** What the browser sends; only this browser gets the reply. */
export type CommandMessage<N extends CommandName = CommandName> = {
  type: 'command'
  id: string // echoed in the reply
  name: N
  args: CommandArgs[N]
}

/** The bridge's answer to one command, to the browser that sent it. */
export type ReplyMessage = {
  type: 'reply'
  protocol: number
  id: string | null
  name: string
  status: 'done' | 'failed' | 'refused' // refused: never reached the robot; failed: the robot said no
  error: string // '' when done
  code: number | null // the robot's RPC code, when it was asked
  seconds: number | null
}
