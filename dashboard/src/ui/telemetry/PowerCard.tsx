// Battery (rt/lf/bmsstate) and main board (rt/lf/mainboardstate), drawn rather than listed: the battery
// as a battery, health as a ring, the cells as columns, temperatures as dots on one track, status words
// as a grid of bits. The numbers are in the hovers.
// The battery card takes checkup's colour when its battery rules (charge, cell spread) have a finding on
// "battery", and lists every message. The board is never coloured: checkup judges none of its fields.
// Its `fans` and `value` never carry a value on this robot (all 0, even with the fans running), so they
// are left out while they read 0 and show up as plain numbers if one ever doesn't.

import { ArrowDownRight, ArrowUpRight, Cpu, Wind } from '@phosphor-icons/react'
import type { ReactNode } from 'react'
import type { Battery, Board } from '../../bridge/protocol'
import type { FindingIndex } from './findingIndex'
import { edge } from './findingIndex'
import { num } from './format'
import type { History } from './history'
import { BarStrip, BatteryGlyph, Bits, DotTrack, IconTrack, Ring, Spark, Unknown } from './marks'
import { guessTitle } from './unknowns'

const CELL_WINDOW_MV = 50 // the cell bars show mean ± this much (wider when a cell is further out)
const TEMP_FULL = 100 // °C: where the temperature track ends. A drawing scale, not a limit

// Which part each main board temperature measures, by its place in the message. A GUESS from the resting
// values (unknowns.ts boardTempParts): the fourth sits near room temperature, so it is drawn as air; the
// first three run hot, so they are drawn as chips, numbered 1 to 3. Change these once it's known.
const BOARD_SENSORS = [
  { Icon: Cpu, name: 'chip 1', n: 1 },
  { Icon: Cpu, name: 'chip 2', n: 2 },
  { Icon: Cpu, name: 'chip 3', n: 3 },
  { Icon: Wind, name: 'air' },
]

// One blue, five steps from light to dark, for the battery's sensors 1 to 5: it says which dot is which
// sensor (see the legend), nothing about the reading. Blue because it is none of checkup's colours nor the
// "?" violet. Each theme has its own five steps, checked against that theme's surface (every step stands
// out from the surface and from its neighbours). A sixth sensor would be drawn neutral.
const SENSOR_FILLS = [
  'bg-[#cce3fd] light:bg-[#6aabf1]',
  'bg-[#9dc8f7] light:bg-[#338ced]',
  'bg-[#6aabf1] light:bg-[#2370cd]',
  'bg-[#338ced] light:bg-[#1757ac]',
  'bg-[#1b64be] light:bg-[#0e3d7e]',
]

/** A small caption over a drawing. */
function Caption({ children }: { children: ReactNode }) {
  return <div className="mb-1.5 text-xs text-placeholder">{children}</div>
}

function span(values: readonly number[]): string {
  return values.length ? `${Math.min(...values)} to ${Math.max(...values)}` : '—'
}

export function BatteryCard({ battery, findings, history }: { battery: Battery | null; findings: FindingIndex; history: History }) {
  if (!battery) return <p className="text-sm text-placeholder">No battery message yet.</p>
  const found = findings.get('battery') ?? []
  const cells = battery.cells
  // Display only, not a verdict: checkup's cell-spread rule computes the same on the bridge and decides
  // there. These numbers only place and label the bars.
  const min = cells.length ? Math.min(...cells) : null
  const max = cells.length ? Math.max(...cells) : null
  const mean = cells.length ? cells.reduce((a, b) => a + b, 0) / cells.length : 0
  const window = Math.max(CELL_WINDOW_MV, ...cells.map((c) => Math.abs(c - mean) * 1.1))
  const marks: Record<number, string> = {}
  if (min !== null && max !== null && max > min) {
    marks[cells.indexOf(min)] = 'min'
    marks[cells.indexOf(max)] = 'max'
  }
  // Which way the current flows is read from its sign, and the sign's meaning is a guess (see the "?").
  const out = battery.current < 0
  return (
    <div className={`grid gap-6 rounded-xs bg-tint px-4 py-4 ${edge(found)}`}>
      <div className="flex flex-wrap items-center gap-x-10 gap-y-4">
        <div className="flex items-center gap-4">
          <BatteryGlyph percent={battery.soc} />
          <div>
            <div className="text-[28px] leading-none font-medium text-on-surface tabular-nums">{battery.soc} %</div>
            <div className="mt-1 text-xs text-placeholder">charge</div>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <Ring percent={battery.soh} />
          <div>
            <div className="text-[17px] leading-none font-medium text-on-surface tabular-nums">{battery.soh} %</div>
            <div className="mt-1 text-xs text-placeholder">health · {battery.cycle} cycles</div>
          </div>
        </div>
        <div className="flex items-center gap-3" title={`current ${battery.current}. ${guessTitle('batteryCurrent')}`}>
          {out ? <ArrowDownRight className="size-9 text-on-surface" aria-hidden /> : <ArrowUpRight className="size-9 text-on-surface" aria-hidden />}
          <div>
            <div className="text-[17px] leading-none font-medium text-on-surface">
              {battery.current === 0 ? 'idle' : out ? 'draining' : 'charging'}
              <Unknown>sign</Unknown>
            </div>
            <div className="mt-1 text-xs text-placeholder tabular-nums">current {battery.current}</div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-6">
        <div>
          <Caption>
            voltage, last 60 s · <span className="text-on-surface tabular-nums">{num(battery.volts, 1)} V</span>
          </Caption>
          <Spark values={history.get('battery.volts') ?? []} className="h-8 w-full" />
        </div>
        <div>
          <Caption>
            current, last 60 s · <span className="text-on-surface tabular-nums">{battery.current}</span>
            <Unknown title={guessTitle('batteryCurrent')}>mA</Unknown>
          </Caption>
          <Spark values={history.get('battery.current') ?? []} className="h-8 w-full" />
        </div>
      </div>

      <div>
        <Caption>
          <span className="tabular-nums">
            {cells.length} cells, each column within ±{Math.round(window)} mV of their mean ({Math.round(mean)} mV) · spread {min === null || max === null ? '—' : max - min} mV
          </span>
        </Caption>
        <BarStrip values={cells} lo={mean - window} hi={mean + window} marks={marks} title={(v, i) => `cell ${i + 1}: ${v} mV`} />
      </div>

      <div className="grid grid-cols-2 gap-6">
        <div title={battery.temperatures.join(' · ')}>
          <Caption>
            {battery.temperatures.length} temperatures · <span className="text-on-surface tabular-nums">{span(battery.temperatures)} °C</span>
          </Caption>
          {/* What each sensor measures isn't known, so the legend only numbers them; the shade matches dot to number. */}
          <DotTrack values={battery.temperatures} lo={0} hi={TEMP_FULL} title={(v, i) => `sensor ${i + 1}: ${v} °C`} fills={SENSOR_FILLS} />
          <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm tabular-nums">
            {battery.temperatures.map((v, i) => (
              <span key={i} className="flex items-center gap-1.5">
                <span className={`size-2.5 rounded-full ${SENSOR_FILLS[i] ?? 'bg-on-surface'}`} aria-hidden />
                <span className="text-placeholder">sensor {i + 1}</span> <span className="text-on-surface">{v} °C</span>
              </span>
            ))}
          </div>
        </div>
        <div>
          <Caption>
            state, one row of bits per number
            <Unknown title={guessTitle('batteryState')} />
          </Caption>
          <Bits words={battery.state} />
        </div>
      </div>

      {(found.length > 0 || battery.version) && (
        <div className="grid gap-1 text-sm">
          {found.map((f) => (
            <div key={f.rule} className="text-on-surface">
              {f.status}: {f.message}
            </div>
          ))}
          {battery.version && <div className="text-xs text-placeholder">firmware {battery.version}</div>}
        </div>
      )}
    </div>
  )
}

export function BoardCard({ board }: { board: Board | null }) {
  if (!board) return <p className="text-sm text-placeholder">No main board message yet.</p>
  // Fields that never carry a value on this robot: only worth a line if that ever changes.
  const stray = [
    ['fans', board.fans],
    ['value', board.value],
  ].filter(([, values]) => (values as (number | null)[]).some((v) => v)) as [string, (number | null)[]][]
  return (
    <div className={`grid gap-6 rounded-xs bg-tint px-4 py-4 ${edge(undefined)}`}>
      <div className="grid grid-cols-2 gap-x-10">
        <div title={board.temperatures.join(' · ')}>
          <Caption>
            {board.temperatures.length} temperatures · <span className="text-on-surface tabular-nums">{span(board.temperatures)} °C</span>
          </Caption>
          <IconTrack values={board.temperatures} icons={BOARD_SENSORS} lo={0} hi={TEMP_FULL} unit="°C" />
        </div>
        <div>
          <Caption>
            state, one row of bits per number
            <Unknown title={guessTitle('boardState')} />
          </Caption>
          <Bits words={board.state} />
        </div>
      </div>
      {stray.map(([name, values]) => (
        <div key={name} className="text-sm text-on-surface tabular-nums">
          <span className="text-placeholder">{name}, normally all 0, now reads</span> {values.map((v) => num(v, 2)).join(' · ')}
        </div>
      ))}
    </div>
  )
}
