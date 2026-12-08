// The core topics: the rate now as a bar against the expected rate (the tick), the last minute of that
// rate as a line, age and dropped. Average and count are in the row's hover. A row takes checkup's colour
// only when checkup has a finding on that topic (topic_flow, dropped). "bad shape" is the bridge's own
// fact (snapshot.bad: the newest message had an unexpected shape), shown as a plain tag.

import type { Snapshot } from '../../bridge/protocol'
import type { FindingIndex } from './findingIndex'
import { edge, withFinding } from './findingIndex'
import { age, num } from './format'
import type { History } from './history'
import { FillBar, Spark } from './marks'

const COLS = 'grid grid-cols-[minmax(9rem,1.4fr)_minmax(4rem,1fr)_5.5rem_minmax(4rem,1fr)_3.5rem_4rem_4.5rem] gap-x-3'
const HEADROOM = 1.25 // the bar and the line are full at 1.25 x the expected rate, so "a bit fast" still shows

export function TopicsTable({ snap, findings, history }: { snap: Snapshot; findings: FindingIndex; history: History }) {
  const topics = Object.values(snap.topics)
  if (!topics.length) return <p className="text-sm text-placeholder">No topics yet.</p>
  return (
    <div className="grid gap-px text-sm tabular-nums">
      <div className={`${COLS} border-l-[3px] border-l-transparent px-2 pb-1 text-xs text-placeholder`}>
        <span>topic</span>
        <span title="Rate over the last 2 s. The tick is the expected rate.">rate now</span>
        <span className="text-right">Hz / expected</span>
        <span title="A small chart of this topic's rate over the last 60 s, as this page saw it: left is a minute ago, right is now. Flat = steady; a dip = messages slowed or stopped. The floor is 0 Hz.">rate, last 60 s</span>
        <span className="text-right" title="Since the newest message">age</span>
        <span className="text-right" title="Lost by the live source; — on a replay">dropped</span>
        <span />
      </div>
      {topics.map((t) => {
        const found = findings.get(t.name)
        const full = t.expected_hz ? t.expected_hz * HEADROOM : null
        const hover = `${t.name}\naverage ${num(t.avg_hz, 1)} Hz over the whole run, ${t.count} messages`
        return (
          <div key={t.name} title={withFinding(hover, found)} className={`${COLS} items-center rounded-xs bg-tint px-2 py-1.5 text-on-surface ${edge(found)}`}>
            <span className="truncate">{t.name}</span>
            <FillBar frac={full && t.hz !== null ? t.hz / full : null} tick={full ? 1 / HEADROOM : undefined} />
            <span className="text-right">
              {num(t.hz, 1)} <span className="text-placeholder">/ {num(t.expected_hz, 0)}</span>
            </span>
            <Spark values={history.get(`hz:${t.name}`) ?? []} lo={0} hi={full ?? undefined} />
            <span className="text-right">{age(t.age_s)}</span>
            <span className="text-right">{t.dropped ?? '—'}</span>
            <span>
              {snap.bad.includes(t.name) && (
                <span className="rounded-xs border border-divider px-1 text-xs text-placeholder" title="The newest message had an unexpected shape">
                  bad shape
                </span>
              )}
            </span>
          </div>
        )
      })}
    </div>
  )
}
