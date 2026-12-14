// Retargeting for Mime (docs/mime.md): a person's arm, as MediaPipe Pose landmarks, -> the robot's
// four arm angles. Pure: no DOM, no scene; the robot's joints come in as a Chain (robot/simArm.ts
// reads it from the loaded URDF).
//
//   const directions = armDirections(worldLandmarks, { mirror: false })   // or a reason it can't
//   const q = solveArm(chain, directions, previousQ)                       // inside the joint limits
//   const smooth = filter.step(q, timeSeconds)                             // ArmFilter: one-euro
//
// Frames: the person's torso frame and the robot's torso_link frame are both x forward, y left,
// z up, so a direction in one is compared with the same direction in the other.

import { Matrix4, Quaternion, Vector3 } from 'three'

// ------------------------------------------------------------------ Types

/** One MediaPipe landmark: metres around the hips (worldLandmarks); visibility 0..1. */
export type Landmark = { x: number; y: number; z: number; visibility?: number }

/** One revolute joint of the robot's arm, as the URDF has it: where it sits in its parent at angle 0,
 *  the axis it turns about, and its limits. */
export type ChainJoint = { name: string; position: Vector3; quaternion: Quaternion; axis: Vector3; lower: number; upper: number }

/** The robot's arm from torso_link: shoulder pitch, roll, yaw, elbow (solved), then the wrist roll
 *  joint, used only for where the wrist is. */
export type Chain = ChainJoint[]

/** Where the upper arm and the forearm point, unit vectors in the torso frame. */
export type ArmDirections = { upper: Vector3; fore: Vector3 }

export type DirectionsResult =
  | { ok: true; directions: ArmDirections; hipsUsed: boolean; swapped: boolean }
  | { ok: false; reason: string }

// MediaPipe Pose's landmark numbers (the person's own left and right).
const POSE = {
  left: { shoulder: 11, elbow: 13, wrist: 15, hip: 23 },
  right: { shoulder: 12, elbow: 14, wrist: 16, hip: 24 },
} as const

export const SOLVED_JOINTS = 4 // shoulder pitch, roll, yaw, elbow
const VISIBLE = 0.5 // below this MediaPipe isn't sure where the point is

// ------------------------------------------------------------------ Landmarks -> directions

/**
 * The arm that drives the robot's left arm, as directions in the person's torso frame.
 * mirror false: the person's left arm, as it is. mirror true: the person's right arm, reflected
 * left <-> right (the robot moves like the person's reflection).
 * The torso's up comes from the hips when they're in the picture; sitting at a desk they usually
 * aren't, and then "up" is the camera's up (fine with an upright webcam).
 */
export function armDirections(landmarks: Landmark[], { mirror }: { mirror: boolean }): DirectionsResult {
  if (landmarks.length < 25) return { ok: false, reason: 'no person in the picture' }
  // Someone miming faces the camera, so in the webcam's own (unflipped) picture their left shoulder is
  // on the right (+x). When the tracker says otherwise it has taken them for someone seen from behind
  // and swapped left and right (it does that from frame to frame when the face is unclear): swap back.
  const swapped = landmarks[POSE.left.shoulder].x < landmarks[POSE.right.shoulder].x
  const side = swapped ? { left: POSE.right, right: POSE.left } : POSE
  const at = (i: number) => new Vector3(landmarks[i].x, landmarks[i].y, landmarks[i].z)
  const seen = (i: number) => (landmarks[i].visibility ?? 1) >= VISIBLE
  const arm = mirror ? side.right : side.left
  const which = mirror ? 'right' : 'left'
  if (!seen(side.left.shoulder) || !seen(side.right.shoulder)) return { ok: false, reason: 'both shoulders need to be in the picture' }
  if (!seen(arm.elbow)) return { ok: false, reason: `your ${which} elbow isn't in the picture` }
  if (!seen(arm.wrist)) return { ok: false, reason: `your ${which} wrist isn't in the picture` }

  // MediaPipe's world axes: x to the picture's right, y down, z away from the camera (right-handed).
  const leftShoulder = at(side.left.shoulder)
  const rightShoulder = at(side.right.shoulder)
  const shoulders = leftShoulder.clone().add(rightShoulder).multiplyScalar(0.5)
  const hipsUsed = seen(side.left.hip) && seen(side.right.hip)
  const up = hipsUsed
    ? shoulders.clone().sub(at(side.left.hip).add(at(side.right.hip)).multiplyScalar(0.5))
    : new Vector3(0, -1, 0)
  const torso = torsoFrame(leftShoulder.clone().sub(rightShoulder), up)
  if (!torso) return { ok: false, reason: 'face the camera: your shoulders look lined up with it' }

  const upper = at(arm.elbow).sub(at(arm.shoulder))
  const fore = at(arm.wrist).sub(at(arm.elbow))
  if (upper.length() < 0.05 || fore.length() < 0.05) return { ok: false, reason: 'your arm is hidden behind you or edge-on' }
  const toTorso = (v: Vector3) => {
    const local = v.applyMatrix4(torso).normalize()
    if (mirror) local.y = -local.y // reflect left <-> right
    return local
  }
  return { ok: true, directions: { upper: toTorso(upper), fore: toTorso(fore) }, hipsUsed, swapped }
}

/** A matrix turning MediaPipe directions into the torso frame (x forward, y left, z up), from the
 *  shoulder line (right -> left) and an up direction; null when they're nearly parallel. */
function torsoFrame(leftward: Vector3, upward: Vector3): Matrix4 | null {
  const z = upward.clone().normalize()
  const y = leftward.clone().sub(z.clone().multiplyScalar(leftward.dot(z)))
  if (y.length() < 1e-3) return null
  y.normalize()
  const x = new Vector3().crossVectors(y, z) // forward, out of the chest
  // Rows x, y, z: a direction's components along forward, left and up.
  return new Matrix4().set(x.x, x.y, x.z, 0, y.x, y.y, y.z, 0, z.x, z.y, z.z, 0, 0, 0, 0, 1)
}

// ------------------------------------------------------------------ Robot: forward kinematics

/** Where the chain's joints sit (torso frame) for these angles: one point per joint, at its axis.
 *  Angles past the end of q count as 0. */
export function jointPoints(chain: Chain, q: readonly number[]): Vector3[] {
  const transform = new Matrix4()
  const step = new Matrix4()
  const turn = new Quaternion()
  const points: Vector3[] = []
  chain.forEach((joint, i) => {
    transform.multiply(step.compose(joint.position, joint.quaternion, ONE))
    points.push(new Vector3().setFromMatrixPosition(transform))
    turn.setFromAxisAngle(joint.axis, q[i] ?? 0)
    transform.multiply(step.makeRotationFromQuaternion(turn))
  })
  return points
}
const ONE = new Vector3(1, 1, 1)

/** The robot's upper arm (shoulder -> elbow) and forearm (elbow -> wrist) directions for these angles.
 *  The shoulder is the roll joint: the pitch joint sits 6 cm inward of the arm, and measuring from
 *  there tilts the upper arm by about 20 degrees. */
export function robotDirections(chain: Chain, q: readonly number[]): ArmDirections {
  const [, shoulder, , elbow, wrist] = jointPoints(chain, q)
  return { upper: elbow.clone().sub(shoulder).normalize(), fore: wrist.clone().sub(elbow).normalize() }
}

// ------------------------------------------------------------------ Solver

/**
 * The four angles that point the robot's upper arm and forearm like `target`, starting from `start`
 * (the last frame's answer, so the arm moves smoothly and an unseen angle keeps its value).
 * Only a really poor fit (the first frame, or a big fast move the solver lost) tries again from a few
 * typical arm poses, and a restart wins only by a clear margin: several arm poses point the same way,
 * and hopping between two nearly equal ones is a snap on screen.
 */
export function solveArm(chain: Chain, target: ArmDirections, start: readonly number[]): number[] {
  let best = refine(chain, target, start)
  let bestError = fitError(chain, target, best)
  if (bestError <= RETRY_ABOVE) return best
  for (const seed of SEEDS) {
    const q = refine(chain, target, seed, 30)
    const error = fitError(chain, target, q)
    if (error < bestError - CLEAR_WIN) [best, bestError] = [q, error]
  }
  return best
}

// Direction error (unit vectors; 0.08 is about 5 degrees) above which the solver tries restarts. Below it,
// the next frames close the gap from where the arm is, without jumping.
const RETRY_ABOVE = 0.08
const CLEAR_WIN = 0.035 // about 2 degrees: a restart must beat the current fit by this much

/** How far the robot's directions are from the target (the worse of the two, unit vectors). */
export function fitError(chain: Chain, target: ArmDirections, q: readonly number[]): number {
  const d = robotDirections(chain, q)
  return Math.max(d.upper.distanceTo(target.upper), d.fore.distanceTo(target.fore))
}

// Typical arm poses to restart from: arm down, forward, out to the side, up; elbow straight or bent.
const SEEDS = [
  [0, 0, 0, 1.5], [0, 0, 0, 0], [-1.5, 0, 0, 1.5], [-1.5, 0, 0, 0], [0, 1.5, 0, 1.5], [0, 1.5, 1.5, 0],
  [-1.5, 1.5, 0, 0], [-2.5, 0, 0, 1.5], [0, 0, 1.5, 0], [0, 0, -1.5, 0], [-0.8, 0.8, -1.5, 0.5],
]

const YAW_PULL = 0.03 // small: a bent elbow's yaw still follows the person

/** Damped least squares with a numerical Jacobian; every step clamped to the joint limits. */
function refine(chain: Chain, target: ArmDirections, start: readonly number[], iterations = 12): number[] {
  const q = start.slice(0, SOLVED_JOINTS)
  const DAMPING = 0.15 // keeps steps small where an angle barely changes the directions (straight elbow)
  const EPS = 1e-4
  const residual = (angles: number[]) => {
    const d = robotDirections(chain, angles)
    return [
      ...d.upper.clone().sub(target.upper).toArray(),
      ...d.fore.clone().sub(target.fore).toArray(),
      // A gentle pull of the shoulder's yaw toward 0. With a straight elbow the yaw only spins the
      // arm about itself, which the directions can't see, and without this it drifts (seen: 135°).
      YAW_PULL * angles[2],
    ]
  }
  for (let iteration = 0; iteration < iterations; iteration++) {
    const r = residual(q)
    if (Math.hypot(...r) < 1e-3) break
    const jacobian = q.map((_, j) => {
      const nudged = q.slice()
      nudged[j] += EPS
      return residual(nudged).map((value, k) => (value - r[k]) / EPS) // column j
    })
    // (J^T J + damping^2 I) dq = -J^T r
    const a = q.map((_, i) => q.map((_, j) => dot(jacobian[i], jacobian[j]) + (i === j ? DAMPING ** 2 : 0)))
    const b = q.map((_, i) => -dot(jacobian[i], r))
    const dq = solveLinear(a, b)
    if (!dq) break
    q.forEach((value, i) => {
      q[i] = clamp(value + dq[i], chain[i].lower, chain[i].upper)
    })
  }
  return q
}

/** Which solved angles sit at a joint limit (the person's pose is past what the robot can do). */
export function atLimit(chain: Chain, q: readonly number[]): boolean[] {
  const MARGIN = 0.01
  return q.map((value, i) => value <= chain[i].lower + MARGIN || value >= chain[i].upper - MARGIN)
}

function dot(a: readonly number[], b: readonly number[]): number {
  return a.reduce((sum, value, i) => sum + value * b[i], 0)
}

function clamp(value: number, lower: number, upper: number): number {
  return Math.min(upper, Math.max(lower, value))
}

/** Gaussian elimination with partial pivoting; null if the system is singular. */
function solveLinear(matrix: number[][], vector: number[]): number[] | null {
  const n = vector.length
  const m = matrix.map((row, i) => [...row, vector[i]])
  for (let col = 0; col < n; col++) {
    let pivot = col
    for (let row = col + 1; row < n; row++) if (Math.abs(m[row][col]) > Math.abs(m[pivot][col])) pivot = row
    if (Math.abs(m[pivot][col]) < 1e-12) return null
    ;[m[col], m[pivot]] = [m[pivot], m[col]]
    for (let row = 0; row < n; row++) {
      if (row === col) continue
      const factor = m[row][col] / m[col][col]
      for (let k = col; k <= n; k++) m[row][k] -= factor * m[col][k]
    }
  }
  return m.map((row, i) => row[n] / row[i])
}

// ------------------------------------------------------------------ Smoothing

/**
 * One-euro filter per number (Casiez et al. 2012): heavy smoothing while a value holds still (no
 * jitter), light while it moves (little lag). Times in seconds.
 */
export class ArmFilter {
  private last: { t: number; value: number[]; speed: number[] } | null = null
  private minCutoffHz: number // smoothing at rest: lower = steadier
  private beta: number // how much speed loosens it: higher = less lag
  private speedCutoffHz = 1.0

  constructor(minCutoffHz = 1.2, beta = 0.4) {
    this.minCutoffHz = minCutoffHz
    this.beta = beta
  }

  setParams(minCutoffHz: number, beta: number) {
    this.minCutoffHz = minCutoffHz
    this.beta = beta
  }

  step(value: readonly number[], t: number): number[] {
    const last = this.last
    if (!last || t <= last.t) {
      this.last = { t, value: value.slice(), speed: value.map(() => 0) }
      return value.slice()
    }
    const dt = t - last.t
    const alpha = (cutoff: number) => 1 / (1 + 1 / (2 * Math.PI * cutoff * dt))
    const speed = value.map((v, i) => lerp(last.speed[i], (v - last.value[i]) / dt, alpha(this.speedCutoffHz)))
    const out = value.map((v, i) => lerp(last.value[i], v, alpha(this.minCutoffHz + this.beta * Math.abs(speed[i]))))
    this.last = { t, value: out, speed }
    return out
  }

  reset() {
    this.last = null
  }
}

function lerp(from: number, to: number, amount: number): number {
  return from + (to - from) * amount
}

/**
 * The smoothing for the person's arm directions, from the pane's slider: 0 = quick but shaky, 1 = very
 * steady but trails behind. Directions are unit vectors, so speeds are about 0-5 per second.
 */
export function directionSmoothing(level: number): { minCutoffHz: number; beta: number } {
  const t = Math.min(1, Math.max(0, level))
  // Geometric, so the middle of the slider is already steady: 0 -> 2 Hz, 0.6 -> 0.64 Hz, 1 -> 0.3 Hz.
  // Tried in simulation (tracker noise ~±3 cm, 30 fps) at 0.6: a held arm shakes ~2° (6.9° before
  // this filter), and a fast 0.5 s sweep catches up about 0.5 s after it ends.
  return { minCutoffHz: 2.0 * 0.15 ** t, beta: 0.5 * 0.1 ** t }
}
