// Both Dex5 hands (rt/dex5/<side>/state), collapsed by default. Open, a hand is drawn as a hand: one
// column per finger, fingertips at the top, each joint a dot in its range. Then the pressure pads and the
// motor temperatures as bars, and power, error and its IMU. Every number is in a cell's hover.
// Checkup's colour only where it has a finding: "<side> hand" (hand error rule) and the hand's motors on
// the summary (the worst of them), "<side>:<motor>" on that motor's cell.
// "Show on the model" turns on the 3D view's pressure view for that hand (robot/handPressure.ts): the
// camera flies to its palm and each pad glows where it (probably) is. One hand at a time; App owns it.

import { useState } from 'react'
import { CaretRight } from '@phosphor-icons/react'
import type { Hand, HandMotor } from '../../bridge/protocol'
import type { Side } from '../../robot/dexHands'
import { HEAT, PRESSURE_FULL } from '../../robot/handPressure'
import type { FindingIndex } from './findingIndex'
import { edge, withFinding, worstFirst } from './findingIndex'
import { deg, hex, list, num, radTitle } from './format'
import { BarStrip, RangeBar, Unknown } from './marks'
import { Field } from './Section'
import { guessTitle } from './unknowns'

const FINGERS = ['thumb', 'index', 'middle', 'ring', 'pinky']
const TEMP_FULL = 100 // °C: a temperature bar is full here. A drawing scale, not a limit

type PressureProps = { pressureHand: Side | null; onPressureHand: (side: Side | null) => void }

export function HandsSection({ hands, findings, pressureHand, onPressureHand }: {
  hands: { left: Hand | null; right: Hand | null }
  findings: FindingIndex
} & PressureProps) {
  return (
    <div className="grid gap-2">
      {(['left', 'right'] as const).map((side) => (
        <HandBlock key={side} side={side} hand={hands[side]} findings={findings} pressureHand={pressureHand} onPressureHand={onPressureHand} />
      ))}
    </div>
  )
}

function HandBlock({ side, hand, findings, pressureHand, onPressureHand }: { side: Side; hand: Hand | null; findings: FindingIndex } & PressureProps) {
  // The hand's details are only built while it is open: 20 motor cells nobody sees cost time 4 times a second.
  const [isOpen, setOpen] = useState(false)
  // Everything checkup has on this hand: the "<side> hand" findings and all of its motors', worst first,
  // so a collapsed hand shows the worst colour (a motor fail isn't hidden by a hand-error warning).
  const all = worstFirst([
    ...(findings.get(`${side} hand`) ?? []),
    ...(hand?.motors.flatMap((m) => findings.get(`${side}:${m.name}`) ?? []) ?? []),
  ])
  return (
    <details className="group rounded-xs bg-tint" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary
        title={withFinding(`${side} hand`, all)}
        className={`flex cursor-pointer list-none items-center gap-2 rounded-xs px-3 py-2 text-sm text-on-surface ${edge(all)}`}
      >
        <CaretRight className="size-3.5 shrink-0 text-placeholder transition-transform group-open:rotate-90" weight="bold" aria-hidden />
        <span className="capitalize">{side} hand</span>
        <span className="whitespace-nowrap text-placeholder">{hand ? `error [${hand.error.join(', ')}]` : 'no message yet'}</span>
        {all.length > 0 && (
          <span className="truncate text-placeholder">
            · {all[0].message}
            {all.length > 1 && ` (+${all.length - 1} more)`}
          </span>
        )}
      </summary>
      {hand && isOpen && (
        <div className="grid gap-4 px-3 pt-1 pb-3">
          <HandMap side={side} hand={hand} findings={findings} />
          <div className="grid grid-cols-2 gap-6">
            <div>
              <div className="mb-1 text-xs text-placeholder">
                pressure pads, highest reading of each ({hand.pad_max.length})<Unknown title={guessTitle('pads')} />
              </div>
              <BarStrip values={hand.pad_max} lo={0} hi={Math.max(50, ...hand.pad_max.map((v) => v ?? 0))} title={(v, i) => `pad ${i + 1}: ${num(v, 0)}`} />
              <PressureToggle on={pressureHand === side} onToggle={(on) => onPressureHand(on ? side : null)} />
            </div>
            <div>
              <div className="mb-1 text-xs text-placeholder">
                motor temperatures °C, slot 0 to {hand.motors.length - 1}
              </div>
              <BarStrip values={hand.motors.map((m) => m.temperature)} lo={0} hi={TEMP_FULL} title={(v, i) => `${hand.motors[i].name}: ${v === null ? 'no sensor' : `${v} °C`}`} />
            </div>
          </div>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-3">
            <Field label={<>power<Unknown title={guessTitle('handPower')} /></>}>{num(hand.power_v)} V · {num(hand.power_a, 3)} A</Field>
            <Field label={<>system<Unknown title={guessTitle('handPower')} /></>}>{num(hand.system_v)} V</Field>
            <Field label="error" title="[0, 0] on a healthy hand">[{hand.error.join(', ')}]</Field>
            {/* The hand never fills in its IMU angles (always 0): shown only if one ever isn't. */}
            {hand.imu.rpy.some((v) => v) && <Field label="IMU rpy °">{hand.imu.rpy.map((v) => deg(v)).join(' · ')}</Field>}
            <Field label="IMU accel m/s²">{list(hand.imu.accel, 2)}</Field>
            <Field label={<>IMU temp<Unknown title={guessTitle('handImuTemp')} /></>}>{hand.imu.temperature}</Field>
          </div>
        </div>
      )}
    </details>
  )
}

/** Turns the 3D view's pressure view on for this hand, with the glow's scale while it's on. */
function PressureToggle({ on, onToggle }: { on: boolean; onToggle: (on: boolean) => void }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-placeholder">
      <button
        type="button"
        aria-pressed={on}
        onClick={() => onToggle(!on)}
        className={`cursor-pointer rounded-xs border-0 px-3 py-1 text-xs transition-colors ${
          on ? 'bg-on-surface text-panel' : 'bg-tint text-on-surface hover:bg-on-surface/10'
        }`}
      >
        {on ? 'Showing on the model' : 'Show on the model'}
      </button>
      {on && (
        <span className="flex items-center gap-2" title="Each pad's reading above the lowest seen since the view was turned on. A drawing scale, not a limit: red here is pressure, not a checkup verdict.">
          <span>0</span>
          <span className="h-1.5 w-20 rounded-xs ring-1 ring-on-surface/15" style={{ background: `linear-gradient(to right, ${HEAT.join(', ')})` }} />
          <span>+{PRESSURE_FULL} above resting</span>
          <Unknown title="Which pad is where on the hand is a guess: 3 per finger (tip, pad, root), then the thumb (tip, pad), then the palm. Press one pad at a time to confirm." />
        </span>
      )}
    </div>
  )
}

/** The 20 motors laid out like the hand seen from its back: fingertips up, thumb on the inside. */
function HandMap({ side, hand, findings }: { side: 'left' | 'right'; hand: Hand; findings: FindingIndex }) {
  // Left hand: pinky on the left, thumb on the right. Right hand: the mirror of it.
  const fingers = side === 'left' ? [...FINGERS].reverse() : FINGERS
  return (
    <div className="grid grid-cols-5 gap-2 text-sm tabular-nums">
      {fingers.map((finger) => {
        // slots run base to tip (robot/joints.py), so reversed puts the tip on top
        const motors = hand.motors.filter((m) => m.name.startsWith(`${finger}_`)).reverse()
        return (
          <div key={finger} className="grid content-start gap-px">
            <div className="pb-1 text-xs text-placeholder capitalize">{finger}</div>
            {motors.map((m) => (
              <MotorCell key={m.slot} m={m} part={m.name.slice(finger.length + 1).replace(/_/g, ' ')} found={findings.get(`${side}:${m.name}`)} />
            ))}
          </div>
        )
      })}
    </div>
  )
}

function MotorCell({ m, part, found }: { m: HandMotor; part: string; found: ReturnType<FindingIndex['get']> }) {
  const hover = [
    `${m.name}, slot ${m.slot}`,
    `q ${radTitle(m.q)} = ${deg(m.q)}° (range ${deg(m.lower)}° .. ${deg(m.upper)}°)`,
    `dq ${radTitle(m.dq, 'rad/s')}`,
    `tau ${num(m.tau, 4)}`,
    `temperature ${m.temperature === null ? 'no sensor' : `${m.temperature} °C`}`,
    `mode ${m.mode} (meaning unconfirmed)`,
    `motorstate ${hex(m.motorstate)}`,
  ].join('\n')
  return (
    <div title={withFinding(hover, found)} className={`grid gap-1.5 bg-on-surface/5 px-2 py-1.5 text-on-surface ${edge(found)}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-xs text-placeholder">{part}</span>
        <span>{deg(m.q, 0)}°</span>
      </div>
      <RangeBar value={m.q} lower={m.lower} upper={m.upper} />
    </div>
  )
}
