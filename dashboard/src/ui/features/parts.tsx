// Small pieces the Features tab's sections share. Neutral colours only: green/amber/red belong to checkup.

import type { ReactNode } from 'react'
import type { ReplyMessage } from '../../bridge/protocol'

/** A feature's block: rule above, title, then its controls. */
export function FeatureSection({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-8 border-t border-on-surface/15 pt-6 first:mt-0 first:border-t-0 first:pt-0">
      <div className="mb-4 flex items-baseline gap-3">
        <h3 className="m-0 text-[20px] leading-tight font-medium text-on-surface">{title}</h3>
        {aside && <span className="text-sm text-placeholder">{aside}</span>}
      </div>
      <div className="grid gap-6">{children}</div>
    </section>
  )
}

/** One control: a label on the left, the control and its reply line on the right. */
export function Control({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[140px_1fr] items-start gap-4">
      <span className="pt-2 text-placeholder">{label}</span>
      <div className="grid min-w-0 gap-1.5">{children}</div>
    </div>
  )
}

/** The bridge's answer to this control's last command, in words. */
export function ReplyLine({ reply, sending, hint }: { reply: ReplyMessage | null; sending: boolean; hint?: ReactNode }) {
  if (sending) return <p className="m-0 text-sm text-placeholder">Sending…</p>
  if (!reply) return hint ? <p className="m-0 text-sm text-placeholder">{hint}</p> : null
  if (reply.status === 'done') {
    const ms = reply.seconds !== null ? ` in ${Math.round(reply.seconds * 1000)} ms` : ''
    return <p className="m-0 text-sm text-placeholder">Done{ms}.</p>
  }
  const what = reply.status === 'refused' ? 'Not sent' : 'The robot refused it'
  const code = reply.code !== null ? ` (${reply.code})` : ''
  return (
    <p role="alert" className="m-0 text-sm text-on-surface">
      {what}: {reply.error}
      {code}
    </p>
  )
}

export const BUTTON =
  'h-9 cursor-pointer rounded-xs border-0 bg-primary px-5 text-sm font-medium text-white disabled:cursor-default disabled:opacity-40'
export const QUIET_BUTTON =
  'h-9 cursor-pointer rounded-xs border-0 bg-tint px-4 text-sm text-on-surface disabled:cursor-default disabled:opacity-40'
