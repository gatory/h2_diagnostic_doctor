// A titled block of the Telemetry tab, with an id the section links at the top jump to.

import type { ReactNode } from 'react'

export function Section({ id, title, aside, children }: { id: string; title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    // A rule above and a larger title set each section apart; scroll-mt leaves room for the sticky links.
    <section id={id} className="mt-10 scroll-mt-20 border-t border-on-surface/15 pt-6">
      <div className="mb-3 flex items-baseline gap-3">
        <h3 className="m-0 text-[20px] leading-tight font-medium text-on-surface">{title}</h3>
        {aside && <span className="text-sm text-placeholder">{aside}</span>}
      </div>
      {children}
    </section>
  )
}

/** Label + value, for the cards. */
export function Field({ label, title, children }: { label: ReactNode; title?: string; children: ReactNode }) {
  return (
    <div title={title} className="min-w-0">
      <div className="text-xs text-placeholder">{label}</div>
      <div className="truncate text-sm text-on-surface tabular-nums">{children}</div>
    </div>
  )
}
