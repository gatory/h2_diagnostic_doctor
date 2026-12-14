// Top left of Home: the robot's state machine (FSM) as a gear row, like a car's P R N D.
//
//   Z › D › R › [ W1  W2 ]
//
// The flow: Zero torque -> Damp -> Ready -> Walk 1 or Walk 2. Walk 1/2 can drop back to Damp, and
// Damp back to Zero torque. Ready is as far as it goes on its own: once the robot is in Ready, the
// Walk pair flashes to say "ready to enter walk mode".
//
// An indicator, not a selector: the dashboard (and the bridge) never change the robot's mode. The
// state comes from the bridge's FSM poller (snapshot.fsm: it asks the robot ~1 Hz, query-only).
//   - one of the five gears: that gear lights up, with its name under the row
//   - another state (Sit, Protection, a mimic clip): no gear lit, the robot's own name under the row
//   - unknown (bridge offline, no walking controller to ask, the robot didn't answer, or no answer for
//     FSM_STALE_S): outlined in red, no name; hovering says why

import { CaretRight } from '@phosphor-icons/react'
import type { Fsm } from '../../bridge/protocol'

export const GEARS = [
  { id: 'zero_torque', short: 'Z', label: 'Zero torque' },
  { id: 'damp', short: 'D', label: 'Damp' },
  { id: 'ready', short: 'R', label: 'Ready' },
  { id: 'walk1', short: 'W1', label: 'Walk 1' },
  { id: 'walk2', short: 'W2', label: 'Walk 2' },
] as const
export type Gear = (typeof GEARS)[number]['id']

const isGear = (value: string | null): value is Gear => GEARS.some((g) => g.id === value)

// An answer older than this means the bridge's poller has stopped: FSM_STALE_S in
// bridge/src/h2_bridge/telemetry/sources/fsm_poller.py (3 missed rounds of ~1 s).
export const FSM_STALE_S = 3

// The query never went out: nothing listens on rt/api/sport/request, i.e. Unitree's walking
// controller isn't running (seen in development mode). NO_SERVICE in bridge/src/h2_bridge/robot_queries.py.
const NO_SERVICE = 3102

/** Why the state is unknown, or null when it's known. */
function unknownWhy(fsm: Fsm | null | undefined, online: boolean): string | null {
  if (!online) return 'Bridge offline'
  if (!fsm) return 'No FSM state from the bridge yet'
  if (fsm.age_s === null || fsm.age_s > FSM_STALE_S) return `No FSM answer for ${Math.round(fsm.age_s ?? 0)} s`
  if (fsm.code === NO_SERVICE) return 'No walking controller to ask (development mode?)'
  if (!fsm.answered) return `The robot didn't answer (error ${fsm.code})`
  return null
}

const LINEAR = GEARS.slice(0, 3) // Z, D, R: one after another
const WALKS = GEARS.slice(3) // W1, W2: either one, from Ready

type Props = {
  fsm: Fsm | null | undefined // snapshot.fsm from the newest message
  online: boolean // the bridge connection is open (an old snapshot must not look current)
}

export function FSMStateBlock({ fsm, online }: Props) {
  const why = unknownWhy(fsm, online)
  const known = why === null && fsm
  const current: Gear | null = known && isGear(fsm.gear) ? fsm.gear : null
  const ready = current === 'ready'
  // A gear's own label; for any other state, the robot's name for it (or its id if unnamed).
  const label = !known ? null : current ? GEARS.find((g) => g.id === current)!.label : (fsm.name ?? `FSM ${fsm.fsm_id}`)

  return (
    // No FSM state: the whole block is outlined and tinted red (border-fail, bg-fail/15), with no
    // label under the gears. border-transparent otherwise keeps the size the same, so nothing jumps.
    <div
      aria-label={`Robot mode: ${label ?? 'unknown'}`}
      title={why ?? undefined}
      className={`pointer-events-auto grid gap-1.5 rounded-xs border-2 px-2 py-1.5 transition-colors
        ${known ? 'border-transparent' : 'border-fail bg-fail/15'}`}
    >
      <div className="flex items-center gap-1">
        {LINEAR.map((g) => (
          <span key={g.id} className="flex items-center gap-1">
            <GearLetter gear={g} current={current} />
            <CaretRight className="size-3.5 text-hud-dim" weight="bold" aria-hidden />
          </span>
        ))}
        {/* The Walk pair, boxed together: either one can follow Ready. While in Ready the box flashes
            (motion-safe: not for people who've asked their system for reduced motion). */}
        <span
          className={`flex items-center gap-0.5 rounded-xs border px-1 transition-colors
            ${ready ? 'border-sky-400 bg-sky-400/15 motion-safe:animate-pulse' : 'border-hud-border'}`}
        >
          {WALKS.map((g) => (
            <GearLetter key={g.id} gear={g} current={current} highlight={ready} />
          ))}
        </span>
      </div>
      {/* The state's name (and "Ready to walk"); nothing at all while the state is unknown. */}
      {label && (
        <div className="flex items-center justify-between gap-3 text-xs">
          <span className="font-medium text-hud">{label}</span>
          {ready && <span className="font-medium text-sky-400 motion-safe:animate-pulse">Ready to walk</span>}
        </div>
      )}
    </div>
  )
}

type GearProps = { gear: (typeof GEARS)[number]; current: Gear | null; highlight?: boolean }

/** One gear: bright and bold when it's the current one, dim otherwise (like a car's gear readout). */
function GearLetter({ gear, current, highlight = false }: GearProps) {
  const on = gear.id === current
  const tone = on ? 'text-hud font-semibold' : highlight ? 'text-sky-400 font-medium' : 'text-hud-dim/50 font-medium'
  return (
    <span
      title={gear.label}
      aria-current={on ? 'true' : undefined}
      className={`grid min-w-7 place-items-center rounded-xs px-1 py-0.5 text-xl tabular-nums transition-colors
        ${tone} ${on ? 'bg-white/10 light:bg-black/8' : ''}`}
    >
      {gear.short}
    </span>
  )
}
