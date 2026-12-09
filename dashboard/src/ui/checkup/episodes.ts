// The Checkup panel's episode log, kept in the browser only: each time a (rule, subject) starts counting as
// warn/fail, and when it clears. Built by diffing successive messages' findings, so it only covers the time
// since this page opened, and only what the panel saw (it re-renders ~4 times a second: an episode that
// started and cleared between two of those is missed; the bridge's run history in checkup.rules still has it).
// Pure functions, no React: no judging either, statuses and times are checkup's.

import type { SnapshotMessage, Status } from '../../bridge/protocol'

/** Newest entries kept; older ones fall off the end. */
export const MAX_EPISODES = 200

export type Episode = {
  key: string // `${rule}/${subject}`
  rule: string
  subject: string
  status: Status // the worst it reached so far
  message: string // checkup's newest message for it
  start: number | null // finding.since: the source's clock
  end: number | null // the message time it was first seen gone; null while ongoing
  restarted: boolean // it was still open when the run restarted (a new server/replay), so its end is unknown
}

export type EpisodeLog = {
  episodes: Episode[] // newest first
  lastT: number | null // the previous message's time
  runStart: number | null // the source's clock when this run's checkup started (t - running_s)
}

export const EMPTY_LOG: EpisodeLog = { episodes: [], lastT: null, runStart: null }

const RANK: Record<Status, number> = { 'no data': -1, pass: 0, warn: 1, fail: 2 }

/** The log after one more message. Returns `log` itself when nothing changed (so React can skip a render). */
export function updateEpisodes(log: EpisodeLog, msg: SnapshotMessage | null): EpisodeLog {
  if (!msg || msg.t === null || msg.t === log.lastT) return log
  const runStart = msg.checkup.running_s === null ? log.runStart : msg.t - msg.checkup.running_s
  // A new run: the clock went backwards, or checkup started again (a restarted server or another replay).
  const restarted =
    log.lastT !== null && (msg.t < log.lastT || (log.runStart !== null && runStart !== null && Math.abs(runStart - log.runStart) > 1))
  const findings = new Map(msg.checkup.findings.map((f) => [`${f.rule}/${f.subject}`, f]))
  const open = new Set<string>()
  const episodes = log.episodes.map((e) => {
    if (e.end !== null || e.restarted) return e
    const f = restarted ? undefined : findings.get(e.key)
    if (!f) return restarted ? { ...e, restarted: true } : { ...e, end: msg.t }
    open.add(e.key)
    const status = RANK[f.status] > RANK[e.status] ? f.status : e.status
    return status === e.status && f.message === e.message ? e : { ...e, status, message: f.message }
  })
  const started: Episode[] = []
  for (const [key, f] of findings) {
    if (open.has(key)) continue
    started.push({ key, rule: f.rule, subject: f.subject, status: f.status, message: f.message,
                   start: f.since, end: null, restarted: false })
  }
  started.sort((a, b) => (b.start ?? 0) - (a.start ?? 0))
  return { episodes: [...started, ...episodes].slice(0, MAX_EPISODES), lastT: msg.t, runStart }
}

/** A time on the source's clock as "m:ss" since the run started, e.g. "2:05"; "—" if unknown. */
export function runTime(t: number | null, runStart: number | null): string {
  if (t === null || runStart === null) return '—'
  const s = Math.max(0, Math.round(t - runStart))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** A length of time, e.g. "0.8 s", "42 s", "3 m 12 s", "2 h 05 m". */
export function duration(seconds: number | null): string {
  if (seconds === null) return '—'
  if (seconds < 10) return `${seconds.toFixed(1)} s`
  const s = Math.round(seconds)
  if (s < 60) return `${s} s`
  if (s < 3600) return `${Math.floor(s / 60)} m ${String(s % 60).padStart(2, '0')} s`
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} m`
}
