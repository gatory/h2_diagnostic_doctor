// The Checkup tab: placeholder until it's built.

import { ComingSoon } from '../ComingSoon'
import type { PanelProps } from '../Panel'

export function CheckupPanel({ open }: PanelProps) {
  return (
    <ComingSoon open={open} title="Checkup">
      Every rule with its status and history. For now, Home's verdict banner lists the current findings.
    </ComingSoon>
  )
}
