// The 31 body joints, grouped by limb with left and right side by side. Per joint: a dot for where q sits
// between its limits, the angle in degrees, torque as a bar from the middle, and the two temperatures as
// bars. Every number is in the row's hover. A row takes checkup's colour only when checkup has a finding
// on it (subject = joint name); the bars are neutral and say nothing about good or bad.

import type { FindingIndex } from './findingIndex'
import { edge, withFinding } from './findingIndex'
import { deg, hex, num, radTitle } from './format'
import { CenterBar, FillBar, RangeBar } from './marks'

/** One row's data. */
export type MotorRow = {
  slot: number
  name: string
  q: number | null
  dq: number | null
  tau: number | null
  temperatures: number[] // surface, winding, °C
  mode: number
  motorstate: number
  lower: number
  upper: number
  notAngle?: boolean // AB mode on a PR linkage joint: q is a raw motor position (greyed, no bar)
}

// The torque column (4.5rem) fits its heading "torque ±99" on one line; at three digits the heading wraps.
// The temperature column (3.25rem) fits "temp °C" on one line.
const COLS = 'grid grid-cols-[6.5rem_minmax(3rem,1fr)_3.25rem_4.5rem_3.25rem] gap-x-3'

// Limb by joint name (bridge/src/h2_bridge/robot/joints.py). The legs are tested before the arms because
// both start with L_ / R_.
const LIMBS: [string, RegExp][] = [
  ['Head', /^head_/],
  ['Waist', /^waist_/],
  ['Left leg', /^L_(hip|knee|ankle)/],
  ['Right leg', /^R_(hip|knee|ankle)/],
  ['Left arm', /^L_/],
  ['Right arm', /^R_/],
]
// How the groups sit on screen: top to bottom like the body, the robot's left on the left.
const ORDER = ['Head', 'Waist', 'Left arm', 'Right arm', 'Left leg', 'Right leg', 'Other']

const TEMP_FULL = 100 // °C: a temperature bar is full here. A drawing scale, not a limit

function limbOf(name: string): string {
  return LIMBS.find(([, test]) => test.test(name))?.[0] ?? 'Other'
}

export function JointsTable({ rows, findings }: { rows: MotorRow[]; findings: FindingIndex }) {
  const groups = new Map<string, MotorRow[]>()
  for (const r of rows) groups.set(limbOf(r.name), [...(groups.get(limbOf(r.name)) ?? []), r])
  // One torque scale for every joint, so bars compare across limbs. It grows with the largest torque
  // right now and never drops under 5: a drawing scale, not a limit.
  const tauScale = Math.max(5, Math.ceil(Math.max(0, ...rows.map((r) => Math.abs(r.tau ?? 0)))))

  return (
    <div className="grid grid-cols-1 gap-2 text-sm tabular-nums min-[1100px]:grid-cols-2">
      {ORDER.filter((limb) => groups.has(limb)).map((limb) => (
        <div key={limb} className="rounded-xs bg-tint py-2">
          <div className={`${COLS} items-baseline border-l-[3px] border-l-transparent px-2 pb-1 text-xs text-placeholder`}>
            <span className="text-sm font-medium text-on-surface">{limb}</span>
            <span title="Where the angle sits between the joint's lower and upper limit. The tick is 0°.">in its range</span>
            <span className="text-right">angle °</span>
            <span title={`Bar from the middle: left is negative. Full at ±${tauScale}. Unit not confirmed (probably N·m).`}>
              torque ±{tauScale}
            </span>
            <span className="whitespace-nowrap" title={`Two bars: surface, winding. Full at ${TEMP_FULL} °C.`}>
              temp °C
            </span>
          </div>
          {groups.get(limb)!.map((r) => (
            <JointRow key={r.slot} r={r} tauScale={tauScale} findings={findings} />
          ))}
        </div>
      ))}
    </div>
  )
}

function JointRow({ r, tauScale, findings }: { r: MotorRow; tauScale: number; findings: FindingIndex }) {
  const found = findings.get(r.name)
  const hover = [
    `${r.name}, slot ${r.slot}`,
    r.notAngle
      ? `AB mode: raw motor position ${num(r.q, 4)}, not an angle`
      : `q ${radTitle(r.q)} = ${deg(r.q)}° (limits ${deg(r.lower)}° .. ${deg(r.upper)}°)`,
    `dq ${radTitle(r.dq, 'rad/s')}`,
    `tau ${num(r.tau)}`,
    `temperatures ${r.temperatures.join(' / ') || '—'} °C (surface / winding)`,
    `mode ${r.mode} (meaning unconfirmed)`,
    `motorstate ${hex(r.motorstate)} (error bits; 0 when healthy)`,
  ].join('\n')
  return (
    <div title={withFinding(hover, found)} className={`${COLS} items-center px-2 py-1 text-on-surface ${edge(found)} ${r.notAngle ? 'opacity-50' : ''}`}>
      <span className="flex min-w-0 items-baseline gap-1.5">
        <span className="truncate">{r.name.replace(/^[LR]_|^head_|^waist_/, '').replace(/_/g, ' ')}</span>
        {/* The raw error bits, shown only when there are some. Plain: checkup's motor_errors rule colours the row. */}
        {r.motorstate !== 0 && <span className="rounded-xs border border-divider px-1 text-[11px] text-placeholder">{hex(r.motorstate)}</span>}
      </span>
      {r.notAngle ? <span className="text-xs text-placeholder">not an angle</span> : <RangeBar value={r.q} lower={r.lower} upper={r.upper} />}
      <span className="text-right">{r.notAngle ? num(r.q, 3) : deg(r.q)}</span>
      <CenterBar value={r.tau} scale={tauScale} />
      <span className="grid gap-0.5">
        {r.temperatures.length ? r.temperatures.map((t, i) => <FillBar key={i} frac={t / TEMP_FULL} />) : <span className="text-placeholder">—</span>}
      </span>
    </div>
  )
}
