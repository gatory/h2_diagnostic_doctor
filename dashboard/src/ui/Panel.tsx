// The box every view's content sits in (Telemetry, Checkup, Features, Replays): it fills its pane
// (the pane's title bar names it, layout/Workspace.tsx) and scrolls. Settings slides in over the
// robot instead (SidePanel.tsx).

import type { ReactNode } from 'react'
import type { BridgeView } from '../bridge/useBridge'

/** What App.tsx gives every view's panel (ui/<view>/<View>Panel.tsx). `open`: its pane is on screen in
 *  the current layout (a hidden panel stays loaded, see layout/Pinned.tsx). Some panels add their own extras. */
export type PanelProps = { open: boolean; view: BridgeView }

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="box-border h-full overflow-y-auto bg-panel p-5">
      {children}
    </section>
  )
}
