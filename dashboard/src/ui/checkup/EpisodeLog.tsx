// The Checkup panel's episode log (episodes.ts): when each finding started and cleared, since this page opened.

import { STATUS_EDGE, STATUS_TEXT } from '../styles'
import { duration, runTime, type EpisodeLog as Log } from './episodes'
import { STATUS_WORD, ruleWords } from './words'

export function EpisodeLog({ log }: { log: Log }) {
  return (
    <section className="mt-8">
      <h3 className="mt-0 mb-1 text-[15px] font-medium text-on-surface">Episode log</h3>
      <p className="mt-0 mb-3 text-xs text-placeholder">
        Since this page opened, newest first. Times are since the run started.
      </p>
      {log.episodes.length === 0 ? (
        <p className="m-0 text-sm text-placeholder">No findings since this page opened.</p>
      ) : (
        <ul className="m-0 grid list-none gap-1 p-0 text-sm">
          {log.episodes.map((e) => (
            <li
              key={`${e.key}@${e.start}`}
              className={`grid grid-cols-[3.5rem_minmax(140px,auto)_1fr_auto] gap-3 rounded-xs border-l-[3px] bg-tint px-3 py-1.5 text-on-surface ${STATUS_EDGE[e.status]}`}
            >
              <span className="text-placeholder tabular-nums">{runTime(e.start, log.runStart)}</span>
              <span>
                <span className="text-placeholder">{ruleWords(e.rule)}</span> · {e.subject}
              </span>
              <span>
                <span className={STATUS_TEXT[e.status]}>{STATUS_WORD[e.status]}</span> · {e.message}
              </span>
              <span className="text-right text-placeholder">
                {e.restarted
                  ? 'run restarted'
                  : e.end === null
                    ? 'ongoing'
                    : `cleared after ${duration(e.start === null ? null : e.end - e.start)}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
