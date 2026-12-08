// Every field the "?" tags mark, in one place: what it reads right now, a guess at what it is, and how
// to check the guess. Grouped into numbered steps, easiest first; fields in one step are settled by the
// same test (unknowns.ts STEPS). A research list, not a verdict: nothing here is judged, and the violet
// edge is not one of checkup's colours.

import type { Snapshot } from '../../bridge/protocol'
import { list, num } from './format'
import { SETTLED, STEPS, UNKNOWNS, type UnknownKey } from './unknowns'

const COLS = 'grid grid-cols-[minmax(8rem,0.8fr)_minmax(7rem,0.9fr)_minmax(10rem,1.6fr)_minmax(10rem,1.6fr)] gap-x-4'

/** The distinct values of something across many motors: "1 · 10". */
function distinct(values: readonly number[]): string {
  return values.length ? [...new Set(values)].sort((a, b) => a - b).join(' · ') : '—'
}

function range(values: readonly (number | null)[], digits = 0): string {
  const seen = values.filter((v): v is number => v !== null)
  return seen.length ? `${num(Math.min(...seen), digits)} to ${num(Math.max(...seen), digits)}` : '—'
}

/** What each unknown field reads in this snapshot. */
function readings(snap: Snapshot): Record<UnknownKey, string> {
  const joints = snap.body?.joints ?? []
  const hands = [snap.hands.left, snap.hands.right].filter((h) => h !== null)
  const handMotors = hands.flatMap((h) => h.motors)
  return {
    batteryCurrent: snap.battery ? String(snap.battery.current) : '—',
    batteryTempParts: snap.battery ? list(snap.battery.temperatures) : '—',
    batteryState: snap.battery ? list(snap.battery.state) : '—',
    boardTempParts: snap.board ? list(snap.board.temperatures) : '—',
    boardState: snap.board ? list(snap.board.state) : '—',
    motorMode: `body ${distinct(joints.map((j) => j.mode))}, hands ${distinct(handMotors.map((m) => m.mode))}`,
    tau: `body ${range(joints.map((j) => j.tau), 1)}`,
    imuTemp: `pelvis ${snap.body?.imu.temperature ?? '—'}, torso ${snap.torso_imu?.temperature ?? '—'}`,
    handImuTemp: hands.map((h) => `${h.side} ${h.imu.temperature}`).join(', ') || '—',
    handPower: hands.map((h) => `${h.side} ${num(h.power_v)} / ${num(h.system_v)}`).join(', ') || '—',
    pads: hands.map((h) => `${h.side} ${range(h.pad_max)}`).join(', ') || '—',
    modeMachine: snap.body ? String(snap.body.mode_machine) : '—',
  }
}

export function UnknownsTable({ snap }: { snap: Snapshot }) {
  const now = readings(snap)
  const keys = Object.keys(UNKNOWNS) as UnknownKey[]
  return (
    <div className="grid gap-5 text-sm">
      {STEPS.map(({ step, title, how }) => (
        <div key={step} className="grid gap-px">
          <div className="mb-1.5 flex items-baseline gap-3">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-unknown/15 text-xs font-medium text-unknown tabular-nums">{step}</span>
            <span className="shrink-0 text-[15px] font-medium text-on-surface">{title}</span>
            <span className="text-placeholder">{how}</span>
          </div>
          {step === 1 && (
            <div className={`${COLS} border-l-[3px] border-l-transparent px-3 pb-1 text-xs text-placeholder`}>
              <span>field</span>
              <span>reads now</span>
              <span>guess</span>
              <span>what to look for</span>
            </div>
          )}
          {keys
            .filter((key) => UNKNOWNS[key].step === step)
            .map((key) => (
              <div key={key} className={`${COLS} rounded-xs border-l-[3px] border-l-unknown bg-tint px-3 py-2 text-on-surface`}>
                <span>{UNKNOWNS[key].field}</span>
                <span className="tabular-nums">{now[key]}</span>
                <span className="text-placeholder">{UNKNOWNS[key].guess}</span>
                <span className="text-placeholder">{UNKNOWNS[key].confirm}</span>
              </div>
            ))}
        </div>
      ))}

      {/* What has been settled: kept so the answer isn't looked up twice. Plain, no violet. */}
      <div className="grid gap-px">
        <div className="mb-1.5 text-[15px] font-medium text-on-surface">Settled</div>
        {SETTLED.map(({ field, result }) => (
          <div key={field} className="grid grid-cols-[minmax(8rem,0.8fr)_minmax(0,4.1fr)] gap-x-4 rounded-xs border-l-[3px] border-l-transparent bg-tint px-3 py-2">
            <span className="text-on-surface">{field}</span>
            <span className="text-placeholder">{result}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
