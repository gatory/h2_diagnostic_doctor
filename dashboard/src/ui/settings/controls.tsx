// Small pieces the Settings sections share: a labelled row, and a two-or-more-way switch.
//
//   <Row label="Theme">
//     <Segmented label="Theme" value={theme} options={THEMES} onChange={onTheme} />
//   </Row>

import type { KeyboardEvent, ReactNode } from 'react'

/** A label on the left (120 px), the control on the right. */
export function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[120px_1fr] items-center gap-4">
      <span className="text-placeholder">{label}</span>
      <div className="min-w-0">{children}</div>
    </div>
  )
}

export type Option<T extends string> = { value: T; label: string }

/** One choice out of a few, drawn as buttons side by side. Works like radio buttons: Tab reaches
 *  the chosen one, the arrow keys move the choice (and wrap around). */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string // read out by screen readers
  value: T
  options: Option<T>[]
  onChange: (value: T) => void
}) {
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = STEP[event.key]
    if (!step) return
    event.preventDefault() // the arrow keys would scroll the panel
    const at = options.findIndex((o) => o.value === value)
    const next = (at + step + options.length) % options.length
    onChange(options[next].value)
    event.currentTarget.querySelectorAll('button')[next]?.focus()
  }

  return (
    <div role="radiogroup" aria-label={label} onKeyDown={onKeyDown} className="inline-flex gap-1 rounded-xs bg-tint p-1">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          tabIndex={value === o.value ? 0 : -1}
          onClick={() => onChange(o.value)}
          className={`cursor-pointer rounded-xs border-0 px-4 py-1.5 text-sm transition-colors ${
            value === o.value ? 'bg-on-surface text-panel' : 'bg-transparent text-placeholder hover:text-on-surface'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

const STEP: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }
