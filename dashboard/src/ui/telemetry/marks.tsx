// The small drawn marks of the Telemetry tab: where a value sits in a range, how big it is, how it moved.
// All of them are drawn in the neutral text colour. They show a value's size, never whether it is good:
// colour is checkup's alone (findingIndex.ts), so a bar here is never green, amber or red.

import type { Icon } from '@phosphor-icons/react'
import type { ReactNode } from 'react'

const clamp01 = (x: number) => Math.min(1, Math.max(0, x))

/** Where `value` sits between `lower` and `upper`: a dot on a track, with a tick at zero when zero is inside. */
export function RangeBar({ value, lower, upper }: { value: number | null; lower: number; upper: number }) {
  if (value === null || !(upper > lower)) return <span className="text-placeholder">—</span>
  const at = clamp01((value - lower) / (upper - lower))
  const zero = lower < 0 && upper > 0 ? -lower / (upper - lower) : null
  return (
    <span className="relative block h-1 rounded-full bg-on-surface/12">
      {zero !== null && <span className="absolute top-1/2 h-2 w-px -translate-y-1/2 bg-on-surface/30" style={{ left: `${zero * 100}%` }} />}
      <span
        className="absolute top-1/2 size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-on-surface"
        style={{ left: `${at * 100}%` }}
      />
    </span>
  )
}

/** A signed value as a bar growing left or right from the middle; the bar is full at ±`scale`. */
export function CenterBar({ value, scale }: { value: number | null; scale: number }) {
  if (value === null) return <span className="text-placeholder">—</span>
  const half = clamp01(Math.abs(value) / scale) * 50
  return (
    <span className="relative block h-1.5 bg-on-surface/8">
      <span
        className={`absolute inset-y-0 bg-on-surface/80 ${value < 0 ? 'rounded-l-xs' : 'rounded-r-xs'}`}
        style={value < 0 ? { right: '50%', width: `${half}%` } : { left: '50%', width: `${half}%` }}
      />
      <span className="absolute top-1/2 left-1/2 h-2.5 w-px -translate-x-1/2 -translate-y-1/2 bg-on-surface/40" />
    </span>
  )
}

/** A share of something as a bar from the left (`frac` 0..1), with an optional tick (e.g. the expected rate). */
export function FillBar({ frac, tick, tall = false }: { frac: number | null; tick?: number; tall?: boolean }) {
  return (
    <span className={`relative block bg-on-surface/8 ${tall ? 'h-2' : 'h-1.5'}`}>
      {frac !== null && <span className="absolute inset-y-0 left-0 rounded-r-xs bg-on-surface/80" style={{ width: `${clamp01(frac) * 100}%` }} />}
      {tick !== undefined && (
        <span className="absolute top-1/2 h-3 w-px -translate-y-1/2 bg-on-surface/50" style={{ left: `${clamp01(tick) * 100}%` }} />
      )}
    </span>
  )
}

/** A row of thin columns, one per value, between `lo` and `hi`. `marks` puts a word under a column. */
export function BarStrip({
  values,
  lo,
  hi,
  title,
  marks = {},
}: {
  values: readonly (number | null)[]
  lo: number
  hi: number
  title: (value: number | null, i: number) => string
  marks?: Record<number, string>
}) {
  const span = hi > lo ? hi - lo : 1
  const anyMark = Object.keys(marks).length > 0
  return (
    <div className="flex gap-0.5">
      {values.map((v, i) => (
        <div key={i} title={title(v, i)} className="min-w-0 max-w-6 flex-1">
          <div className="flex h-9 items-end bg-on-surface/5">
            {v !== null && (
              // at least 4%: a value at the bottom of the window still shows as a sliver
              <div className="w-full rounded-t-xs bg-on-surface/80" style={{ height: `${Math.max(4, clamp01((v - lo) / span) * 100)}%` }} />
            )}
          </div>
          {anyMark && <div className="h-4 text-center text-[11px] leading-4 text-placeholder">{marks[i] ?? ''}</div>}
        </div>
      ))}
    </div>
  )
}

/** The last minute of one value as a line (history.ts). `lo`/`hi` fix the scale; left out, it fits the data. */
export function Spark({ values, lo, hi, className = 'h-5 w-full' }: { values: readonly (number | null)[]; lo?: number; hi?: number; className?: string }) {
  const seen = values.filter((v): v is number => v !== null)
  if (seen.length < 2) return <span className={`block ${className}`} />
  let min = lo ?? Math.min(...seen)
  let max = hi ?? Math.max(...seen)
  if (max - min < 1e-9) {
    // a flat line sits in the middle, not on the floor
    min -= 1
    max += 1
  }
  const W = 100
  const H = 20
  const step = W / Math.max(1, values.length - 1)
  // One list of points per unbroken run: a gap (null) ends a run, so the line is never drawn across it.
  const runs: [number, number][][] = []
  let run: [number, number][] | null = null
  values.forEach((v, i) => {
    if (v === null) {
      run = null
      return
    }
    if (!run) runs.push((run = []))
    run.push([i * step, H - 1 - clamp01((v - min) / (max - min)) * (H - 2)])
  })
  const line = (pts: [number, number][]) => pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join('')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className={`block text-on-surface ${className}`} aria-hidden>
      {/* a light wash down to the floor, so a steady value reads as a chart of "flat", not as a rule */}
      {runs.map((pts, i) => (
        <path key={`a${i}`} d={`${line(pts)}L${pts[pts.length - 1][0].toFixed(1)},${H}L${pts[0][0].toFixed(1)},${H}Z`} fill="currentColor" fillOpacity="0.1" />
      ))}
      {runs.map((pts, i) => (
        <path key={`l${i}`} d={line(pts)} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  )
}

/** Roll and pitch as a bubble level: the dot moves off centre as the body tilts. The ring is `ringDeg` of tilt. */
export function Level({ rollDeg, pitchDeg, ringDeg = 10 }: { rollDeg: number | null; pitchDeg: number | null; ringDeg?: number }) {
  const R = 40 // the ring's radius in the 100 x 100 drawing
  const has = rollDeg !== null && pitchDeg !== null
  // Past 1.2 rings the dot stops at the edge of the drawing: the numbers beside it still say how far.
  let x = has ? rollDeg / ringDeg : 0
  let y = has ? pitchDeg / ringDeg : 0
  const r = Math.hypot(x, y)
  if (r > 1.2) {
    x *= 1.2 / r
    y *= 1.2 / r
  }
  return (
    <svg viewBox="0 0 100 100" className="block size-28 text-on-surface" aria-hidden>
      <circle cx="50" cy="50" r={R} fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="1" />
      <circle cx="50" cy="50" r={R / 2} fill="none" stroke="currentColor" strokeOpacity="0.12" strokeWidth="1" />
      <path d="M50,6 V94 M6,50 H94" stroke="currentColor" strokeOpacity="0.12" strokeWidth="1" />
      {has && <circle cx={50 + x * R} cy={50 + y * R} r="5" fill="currentColor" />}
    </svg>
  )
}

/** A violet "?" tag on a field whose meaning or unit isn't confirmed. Not a verdict: it only says
 *  "look this up" (the Unknowns section lists each one with a guess). Never used on a judged value. */
export function Unknown({ children, title }: { children?: ReactNode; title?: string }) {
  return (
    <span title={title} className="ml-1.5 rounded-xs border border-unknown bg-unknown/15 px-1 text-[11px] font-medium whitespace-nowrap text-unknown">
      ?{children && <> {children}</>}
    </span>
  )
}

/** Several readings on one shared track from `lo` to `hi`: a dot each, so their spread shows at a glance.
 *  `fills[i]` is the background class of dot i, for telling the dots apart; left out, they are all neutral. */
export function DotTrack({ values, lo, hi, title, fills }: { values: readonly (number | null)[]; lo: number; hi: number; title: (value: number, i: number) => string; fills?: readonly string[] }) {
  const span = hi > lo ? hi - lo : 1
  return (
    <div>
      <div className="relative h-3">
        <span className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-on-surface/12" />
        {values.map(
          (v, i) =>
            v !== null && (
              <span
                key={i}
                title={title(v, i)}
                className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-panel ${fills?.[i] ?? 'bg-on-surface'}`}
                style={{ left: `${clamp01((v - lo) / span) * 100}%` }}
              />
            ),
        )}
      </div>
      <div className="mt-0.5 flex justify-between text-[11px] text-placeholder tabular-nums">
        <span>{lo}</span>
        <span>{hi}</span>
      </div>
    </div>
  )
}

/** Raw status words as a grid of bits: one row per number, bit 0 on the right, a lit square per bit that is on.
 *  For fields that look like flags: a change shows as a square turning on or off. */
export function Bits({ words, width = 16 }: { words: readonly number[]; width?: number }) {
  return (
    <div className="grid w-fit gap-0.5">
      {words.map((word, row) => {
        const on = Array.from({ length: width }, (_, i) => width - 1 - i).filter((bit) => (word >>> bit) & 1)
        return (
          <div key={row} className="flex gap-0.5" title={`number ${row + 1}: ${word} = 0x${word.toString(16).toUpperCase()}${on.length ? `, bits on: ${on.join(', ')}` : ', no bits on'}`}>
            {Array.from({ length: width }, (_, i) => width - 1 - i).map((bit) => (
              <span key={bit} className={`size-2 ${(word >>> bit) & 1 ? 'bg-on-surface' : 'bg-on-surface/10'}`} />
            ))}
          </div>
        )
      })}
    </div>
  )
}

/** A battery drawn as a battery, filled to `percent`. */
export function BatteryGlyph({ percent }: { percent: number }) {
  return (
    <span className="flex items-center" aria-hidden>
      <span className="block h-12 w-28 rounded-xs border-2 border-on-surface/50 p-0.5">
        <span className="block h-full bg-on-surface/85" style={{ width: `${clamp01(percent / 100) * 100}%` }} />
      </span>
      <span className="block h-5 w-1 rounded-r-xs bg-on-surface/50" />
    </span>
  )
}

/** A share of a whole as a ring (`percent` 0..100). */
export function Ring({ percent }: { percent: number }) {
  const C = 2 * Math.PI * 16
  return (
    <svg viewBox="0 0 40 40" className="block size-12 -rotate-90 text-on-surface" aria-hidden>
      <circle cx="20" cy="20" r="16" fill="none" stroke="currentColor" strokeOpacity="0.12" strokeWidth="4" />
      <circle cx="20" cy="20" r="16" fill="none" stroke="currentColor" strokeWidth="4" strokeDasharray={`${clamp01(percent / 100) * C} ${C}`} />
    </svg>
  )
}

/** Like DotTrack, but each reading is its own icon, so it is clear which sensor is where. Every other
 *  icon sits on the opposite side of the track, so two close readings don't cover each other. Under it,
 *  each icon with its name and reading. `icons[i]` belongs to `values[i]`; `n` puts a small number beside
 *  the icon, for telling apart several sensors of one kind. */
export function IconTrack({ values, icons, lo, hi, unit }: { values: readonly (number | null)[]; icons: readonly { Icon: Icon; name: string; n?: number }[]; lo: number; hi: number; unit: string }) {
  const span = hi > lo ? hi - lo : 1
  return (
    <div>
      <div className="relative h-11">
        <span className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-on-surface/12" />
        {values.map((v, i) => {
          const icon = icons[i]
          if (v === null || !icon) return null
          return (
            <span
              key={i}
              title={`${icon.name}: ${v} ${unit}`}
              className={`absolute flex -translate-x-1/2 items-end text-on-surface ${i % 2 ? 'bottom-0' : 'top-0'}`}
              style={{ left: `${clamp01((v - lo) / span) * 100}%` }}
            >
              <icon.Icon className="block size-5" aria-label={icon.name} />
              {icon.n !== undefined && <span className="text-[11px] leading-none font-medium tabular-nums">{icon.n}</span>}
            </span>
          )
        })}
      </div>
      <div className="flex justify-between text-[11px] text-placeholder tabular-nums">
        <span>{lo}</span>
        <span>{hi}</span>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm tabular-nums">
        {values.map((v, i) => {
          const LegendIcon = icons[i]?.Icon
          return (
            <span key={i} className="flex items-center gap-1.5">
              {LegendIcon && <LegendIcon className="size-4 text-on-surface" aria-hidden />}
              <span className="text-placeholder">{icons[i]?.name ?? `sensor ${i + 1}`}</span>
              <span className="text-on-surface">{v === null ? '—' : `${v} ${unit}`}</span>
            </span>
          )
        })}
      </div>
    </div>
  )
}
