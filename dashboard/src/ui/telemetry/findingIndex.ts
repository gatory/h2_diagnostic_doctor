// Checkup's findings by subject, so a row can take checkup's colour. The dashboard never judges values:
// a row is coloured only when checkup has a finding whose subject names it.
//
// Subjects the rules use (bridge/src/h2_bridge/checkup/rules/): a joint name ("L_knee"), "<side>:<motor>"
// for hand motors, a topic name, "battery", "<side> hand", "IMU roll" / "IMU pitch".
// Two rules can report on one subject (battery: charge and cell spread; a joint: at its limit and
// frozen), so a subject keeps every finding.

import type { Finding, Status } from '../../bridge/protocol'
import { STATUS_EDGE } from '../styles'

export type FindingIndex = Map<string, Finding[]>

/** Which status wins when several findings land on one row: fail > warn > no data > pass. */
const RANK: Record<Status, number> = { fail: 3, warn: 2, 'no data': 1, pass: 0 }

/** Every finding per subject, in the order the bridge sends them (worst first). */
export function indexFindings(findings: readonly Finding[]): FindingIndex {
  const index: FindingIndex = new Map()
  for (const f of findings) {
    const list = index.get(f.subject)
    if (list) list.push(f)
    else index.set(f.subject, [f])
  }
  return index
}

/** Findings sorted worst first (the earlier one stays first on a tie). For lists merged from several subjects. */
export function worstFirst(findings: readonly Finding[]): Finding[] {
  return [...findings].sort((a, b) => RANK[b.status] - RANK[a.status])
}

/** The worst of some findings, or undefined when there are none. */
export function worst(findings: readonly Finding[] | undefined): Finding | undefined {
  return findings?.length ? worstFirst(findings)[0] : undefined
}

/** The left-edge classes for a row: the worst finding's colour, or a transparent edge so rows stay aligned. */
export function edge(findings: readonly Finding[] | undefined): string {
  const f = worst(findings)
  return `border-l-[3px] ${f ? STATUS_EDGE[f.status] : 'border-l-transparent'}`
}

/** A hover title that adds every finding's message to a row's own title, one per line. */
export function withFinding(title: string, findings: readonly Finding[] | undefined): string {
  return [title, ...(findings ?? []).map((f) => `${f.status}: ${f.message}`)].join('\n')
}
