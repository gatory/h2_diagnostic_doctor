// The Settings tab: placeholder until it's built.

import { ComingSoon } from '../ComingSoon'
import type { PanelProps } from '../Panel'

export function SettingsPanel({ open }: PanelProps) {
  return (
    <ComingSoon open={open} title="Settings">
      Nothing to set yet. The bridge address can be changed with ?bridge=ws://host:8765 in the page's URL.
    </ComingSoon>
  )
}
