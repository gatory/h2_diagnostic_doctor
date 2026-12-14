// The Replays view: placeholder until it's built.

import { ComingSoon } from '../ComingSoon'
import type { PanelProps } from '../Panel'

export function ReplaysPanel(_: PanelProps) {
  return (
    <ComingSoon title="Replays">
      Browsing and playing recordings from here needs a server command that lists them. For now, run
      `h2-doctor server replay [FILE]` and watch it on Home.
    </ComingSoon>
  )
}
