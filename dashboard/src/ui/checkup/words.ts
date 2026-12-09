// Words for checkup's statuses and rule ids in the Checkup panel.

import type { Status } from '../../bridge/protocol'

export const STATUS_WORD: Record<Status, string> = { pass: 'Pass', warn: 'Warning', fail: 'Fail', 'no data': 'No data' }

/** A rule id as words, e.g. "joint_limits" -> "Joint limits". The bridge doesn't send rule titles (yet). */
export function ruleWords(rule: string): string {
  const words = rule.replaceAll('_', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}
