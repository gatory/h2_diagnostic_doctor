// The FSM poller's newest answer (snapshot.fsm), as the same gear row Home shows (Z, D, R, W1, W2) plus
// the raw facts. Facts only: no checkup rule judges the FSM, so the card is never coloured. The error
// code is spelled out (robot_queries.ERROR_NAMES); 3102 means nothing is listening, i.e. no walking
// controller to ask (development mode), not an error of ours.

import { CaretRight } from '@phosphor-icons/react'
import type { Fsm } from '../../bridge/protocol'
import { GEARS } from '../home/FSMStateBlock'
import { edge } from './findingIndex'
import { age } from './format'
import { Field } from './Section'

const CODE_NAMES: Record<number, string> = {
  0: 'answered',
  3001: 'unknown error',
  3102: 'no walking controller to ask (development mode?)',
  3103: 'API not registered',
  3104: 'no answer (timeout)',
  3105: 'answer to another API',
  3106: 'bad answer data',
  3107: 'invalid lease',
  3201: "service couldn't send",
}

export function FsmCard({ fsm }: { fsm: Fsm | null | undefined }) {
  if (fsm === undefined) return <p className="text-sm text-placeholder">This bridge doesn't send the FSM state.</p>
  if (fsm === null) return <p className="text-sm text-placeholder">No FSM answer yet.</p>
  const current = fsm.answered ? fsm.gear : null // an unanswered round lights no gear
  return (
    <div className={`grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-8 gap-y-3 rounded-xs bg-tint px-3 py-3 ${edge(undefined)}`}>
      <div className="flex items-center gap-1" aria-label={`Robot mode: ${fsm.name ?? 'unknown'}`}>
        {GEARS.map((g, i) => (
          <span key={g.id} className="flex items-center gap-1">
            {/* a caret between the gears that follow each other; Walk 1 and Walk 2 are alternatives */}
            {i > 0 && i < 4 && <CaretRight className="size-3 text-placeholder" weight="bold" aria-hidden />}
            <span
              title={g.label}
              aria-current={g.id === current ? 'true' : undefined}
              className={`grid min-w-8 place-items-center rounded-xs px-1.5 py-1 text-[17px] font-medium tabular-nums ${
                g.id === current ? 'bg-on-surface/12 text-on-surface' : 'text-placeholder/50'
              }`}
            >
              {g.short}
            </span>
          </span>
        ))}
      </div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(7rem,1fr))] gap-3">
        <Field label="name">{fsm.name ?? '—'}</Field>
        <Field label="FSM id">{fsm.fsm_id ?? '—'}</Field>
        <Field label="answered" title={CODE_NAMES[fsm.code] ?? `RPC error ${fsm.code}`}>
          {fsm.answered ? 'yes' : `no · ${CODE_NAMES[fsm.code] ?? `RPC error ${fsm.code}`}`}
        </Field>
        <Field label="code">{fsm.code}</Field>
        <Field label="age" title="Since that answer, on the source's clock: grows if the poller stops">
          {age(fsm.age_s)}
        </Field>
      </div>
    </div>
  )
}
