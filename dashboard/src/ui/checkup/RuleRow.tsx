// One checkup rule with findings in the Checkup panel: its worst finding right now and (expanded) every subject
// it has a finding on. Built from checkup.findings only; everything shown is checkup's, nothing is judged here.

import { CaretDown, CaretRight } from '@phosphor-icons/react'
import type { Finding } from '../../bridge/protocol'
import { STATUS_EDGE, STATUS_FILL, STATUS_TEXT } from '../styles'
import { runTime } from './episodes'
import { STATUS_WORD, ruleWords } from './words'

type Props = {
  rule: string // e.g. "joint_limits"
  findings: Finding[] // this rule's findings counting right now, worst first (never empty)
  runStart: number | null
  expanded: boolean
  onToggle: () => void
}

export function RuleRow({ rule, findings, runStart, expanded, onToggle }: Props) {
  const status = findings[0].status // findings come worst first
  const Caret = expanded ? CaretDown : CaretRight
  return (
    <li className={`rounded-xs border-l-[3px] bg-tint ${STATUS_EDGE[status]}`}>
      <button
        onClick={onToggle}
        aria-expanded={expanded}
        className="grid w-full cursor-pointer grid-cols-[auto_1fr_auto_auto] items-center gap-3 border-0 bg-transparent px-3 py-2.5 text-left text-on-surface"
      >
        <span className={`size-2 rounded-full ${STATUS_FILL[status]}`} />
        <span className="font-medium">{ruleWords(rule)}</span>
        <span className="text-right text-xs text-placeholder">
          {findings.length} {findings.length === 1 ? 'subject' : 'subjects'}
        </span>
        <span className={`flex w-24 items-center justify-end gap-1.5 text-sm ${STATUS_TEXT[status]}`}>
          {STATUS_WORD[status]}
          <Caret size={14} className="text-placeholder" />
        </span>
      </button>
      {expanded && (
        <ul className="m-0 grid list-none gap-1 px-3 pb-3 pl-8 text-sm">
          {findings.map((f) => (
            <li key={f.subject} className="grid grid-cols-[minmax(110px,auto)_1fr_auto] gap-3 text-on-surface">
              <span className="text-placeholder">{f.subject}</span>
              <span>
                <span className={STATUS_TEXT[f.status]}>{STATUS_WORD[f.status]}</span> · {f.message}
              </span>
              <span className="text-right text-placeholder tabular-nums">since {runTime(f.since, runStart)}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}
