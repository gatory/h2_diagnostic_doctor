// Placeholder panel for views that aren't built yet (used inside ui/<view>/<View>Panel.tsx until it's built).

import type { ReactNode } from 'react'
import { Panel } from './Panel'

export function ComingSoon({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Panel title={title}>
      <p className="max-w-[560px] text-placeholder">{children}</p>
    </Panel>
  )
}
