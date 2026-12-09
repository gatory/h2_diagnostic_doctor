// The Checkup tab: checkup's overall verdict, what is wrong right now grouped by rule (checkup.findings), and an
// episode log of findings starting and clearing since this page opened (episodes.ts, browser only).
// Built only from what the bridge already sends; a list of every rule (passing ones too) waits for the checkup
// protocol to be designed with the routines (temp/backlog.md).
// It only shows checkup's verdicts and text: nothing is judged here.

import { useState } from 'react'
import type { Finding } from '../../bridge/protocol'
import type { BridgeView } from '../../bridge/useBridge'
import { Panel, type PanelProps } from '../Panel'
import { STATUS_TEXT } from '../styles'
import { EpisodeLog } from './EpisodeLog'
import { EMPTY_LOG, duration, updateEpisodes } from './episodes'
import { RuleRow } from './RuleRow'
import { STATUS_WORD } from './words'

/** What to say instead of the rules when there's nothing to show yet; null when there is. */
function waitingText({ state, latest, url }: BridgeView): string | null {
  if (state === 'closed') return `The bridge can't be reached (${url}). Retrying…`
  if (state === 'connecting') return `Connecting to ${url}…`
  if (!latest) return 'Connected. Waiting for the first snapshot…'
  return null
}

const CARD = 'rounded-xs bg-tint p-4'
const CARD_VALUE = 'mt-1 text-[22px] leading-tight'

export function CheckupPanel({ open, view }: PanelProps) {
  const [stored, setStored] = useState(EMPTY_LOG)
  // Rules the user opened or closed by hand; the others start open.
  const [toggled, setToggled] = useState<Record<string, boolean>>({})
  const latest = view.latest

  // Updated while rendering (not in an effect), so the log and the rules always show the same message.
  // updateEpisodes returns the same object for a message it has seen, so this settles after one extra render.
  const log = updateEpisodes(stored, latest)
  if (log !== stored) setStored(log)

  const waiting = waitingText(view)
  const checkup = latest?.checkup
  // Findings grouped by rule, worst rule first (findings come worst first, so a rule's first finding is its worst).
  const byRule = new Map<string, Finding[]>()
  for (const f of checkup?.findings ?? []) byRule.set(f.rule, [...(byRule.get(f.rule) ?? []), f])
  // The source's clock when this run's checkup started, from this message (no wait for the log's first update).
  const runStart = latest?.t != null && checkup?.running_s != null ? latest.t - checkup.running_s : null

  return (
    <Panel open={open} title="Checkup">
      {waiting || !checkup ? (
        <p className="m-0 text-placeholder">{waiting}</p>
      ) : (
        <>
          <div className="mb-4 grid grid-cols-[repeat(auto-fill,minmax(160px,1fr))] gap-2">
            <div className={CARD}>
              <div className="text-placeholder">Now</div>
              <div className={`${CARD_VALUE} ${checkup.preflight ? 'text-on-surface' : STATUS_TEXT[checkup.now]}`}>
                {checkup.preflight ? 'Preflight…' : STATUS_WORD[checkup.now]}
              </div>
            </div>
            <div className={CARD}>
              <div className="text-placeholder">Worst this run</div>
              <div className={`${CARD_VALUE} ${STATUS_TEXT[checkup.worst]}`}>{STATUS_WORD[checkup.worst]}</div>
            </div>
            <div className={CARD}>
              <div className="text-placeholder">Judging for</div>
              <div className={`${CARD_VALUE} text-on-surface`}>{duration(checkup.running_s)}</div>
            </div>
          </div>

          {checkup.preflight && (
            <div className="mb-4">
              <div className="mb-1.5 text-sm text-placeholder">
                Preflight: {Math.floor(checkup.running_s ?? 0)} / {checkup.preflight_s} s before the verdict counts
              </div>
              <span className="block h-[3px] w-full overflow-hidden rounded-sm bg-tint">
                <span
                  className="block h-full bg-on-surface transition-[width] duration-250 ease-linear"
                  style={{ width: `${Math.min(1, (checkup.running_s ?? 0) / checkup.preflight_s) * 100}%` }}
                />
              </span>
            </div>
          )}

          <p className="mt-0 mb-2 text-xs text-placeholder">
            {byRule.size === 0 ? 'No findings right now.' : 'What counts as wrong right now, by rule.'}
          </p>
          <ul className="m-0 grid list-none gap-1 p-0">
            {[...byRule].map(([rule, findings]) => {
              const expanded = toggled[rule] ?? true
              return (
                <RuleRow
                  key={rule}
                  rule={rule}
                  findings={findings}
                  runStart={runStart}
                  expanded={expanded}
                  onToggle={() => setToggled((t) => ({ ...t, [rule]: !expanded }))}
                />
              )
            })}
          </ul>

          <EpisodeLog log={log} />
        </>
      )}
    </Panel>
  )
}
