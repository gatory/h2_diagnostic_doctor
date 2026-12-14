// The Telemetry tab: everything the robot reports right now, from the newest snapshot. Headline tiles,
// then topics, joints, IMUs, battery, board, FSM, hands and the unknown fields. Checkup's own results
// (its verdict, the list of findings) live in the Checkup tab; here they only colour the rows they are about.
// Values are drawn (marks.tsx: dots in a range, bars, the last minute as a line) so they read at a glance;
// the numbers are still there, mostly on hover.
// It only shows what the bridge sent: a row takes green/amber/red only when checkup has a finding on it
// (matched by subject, findingIndex.ts); nothing here judges a value, and every drawn mark is neutral.
// Violet "?" tags mark fields whose meaning isn't confirmed (unknowns.ts): a "look this up", not a verdict.
//
// The panel stays mounted while another tab is open, so its content is only redrawn while it is open
// (PanelBody below): hidden, it cost about 34 ms of script every second (measured 2026-12-07).

import { memo, useEffect, useMemo, useRef, useState } from 'react'
import type { Joint } from '../../bridge/protocol'
import type { BridgeView } from '../../bridge/useBridge'
import type { Side } from '../../robot/dexHands'
import { Panel, type PanelProps } from '../Panel'
import { indexFindings } from './findingIndex'
import { FsmCard } from './FsmCard'
import { HandsSection } from './HandsSection'
import { useHistory, type History } from './history'
import { ImuTable } from './ImuTable'
import { JointsTable, type MotorRow } from './JointsTable'
import { Unknown } from './marks'
import { BatteryCard, BoardCard } from './PowerCard'
import { Section } from './Section'
import { TopicsTable } from './TopicsTable'
import { guessTitle } from './unknowns'
import { UnknownsTable } from './UnknownsTable'

// In AB mode (mode_pr 1) these body slots (ankles, waist) report a raw motor position, not an angle.
// PR_LINKAGE_JOINTS / MODE_AB in bridge/src/h2_bridge/robot/joints.py.
const PR_LINKAGE_SLOTS = new Set([4, 5, 10, 11, 13, 14])
const MODE_AB = 1

const SECTIONS = [
  ['tm-topics', 'Topics'],
  ['tm-joints', 'Joints'],
  ['tm-imus', 'IMUs'],
  ['tm-battery', 'Battery'],
  ['tm-board', 'Board'],
  ['tm-fsm', 'FSM'],
  ['tm-hands', 'Hands'],
  ['tm-unknowns', 'Unknowns'],
] as const

// The Source tile's look per source. These are identity colours (which kind of data this is), not
// verdicts: green = the live robot, blue = a recording being replayed, grey = nothing arriving.
const SOURCE = {
  live: { word: 'Live', box: 'bg-ok/15', text: 'text-ok', dot: 'bg-ok' },
  replay: { word: 'Replay', box: 'bg-sky-400/15', text: 'text-sky-400 light:text-sky-700', dot: 'bg-sky-400 light:bg-sky-700' },
  waiting: { word: 'Waiting…', box: 'bg-tint', text: 'text-placeholder', dot: 'bg-placeholder' },
  offline: { word: 'Offline', box: 'bg-tint', text: 'text-placeholder', dot: 'bg-placeholder' },
} as const

function sourceOf({ state, latest }: BridgeView): keyof typeof SOURCE {
  if (state !== 'open') return 'offline'
  return latest ? latest.source : 'waiting'
}

/** The robot's up time from LowState_'s `tick`, which counts milliseconds (Unitree's H2 SDK docs:
 *  "increments every 1 ms", docs/robot_findings.md): "42 s", "17 min 52 s", "2 h 05 min". */
function upTime(tick: number): string {
  const s = Math.floor(tick / 1000)
  if (s < 60) return `${s} s`
  if (s < 3600) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} min`
}

function metrics({ latest }: BridgeView): { label: string; value: string; title?: string }[] {
  const snap = latest?.snapshot
  const joints = snap?.body?.joints ?? []
  const topics = Object.values(snap?.topics ?? {})
  return [
    { label: 'Up time', value: snap?.body ? upTime(snap.body.tick) : '—', title: snap?.body ? `tick ${snap.body.tick}: the robot counts milliseconds since its low-level controller started` : undefined },
    { label: 'Battery', value: snap?.battery ? `${snap.battery.soc} %` : '—' },
    { label: 'Joints reporting', value: snap?.body ? `${joints.filter((j) => j.q !== null).length} / ${joints.length}` : '—' },
    { label: 'Topics flowing', value: snap ? `${topics.filter((t) => t.hz).length} / ${topics.length}` : '—' },
  ]
}

/** The section links: a bar that sticks to the top of the panel and marks the section being read. */
function SectionNav() {
  const ref = useRef<HTMLElement>(null)
  const [active, setActive] = useState<string>(SECTIONS[0][0])
  useEffect(() => {
    const scroller = ref.current?.closest('section') // the Panel: it is what scrolls
    if (!scroller) return
    const update = () => {
      // the last section whose top has passed under the bar
      const line = scroller.getBoundingClientRect().top + 100
      let current: string = SECTIONS[0][0]
      for (const [id] of SECTIONS) {
        const el = document.getElementById(id)
        if (el && el.getBoundingClientRect().top <= line) current = id
      }
      setActive(current)
    }
    update()
    scroller.addEventListener('scroll', update, { passive: true })
    return () => scroller.removeEventListener('scroll', update)
  }, [])
  return (
    // Stuck to the top of the panel while it scrolls (-top-5 cancels the panel's padding; pt-4 keeps a
    // little air above the bar once it is stuck). Kept on one line
    // (it scrolls sideways when the panel is narrow): Section's scroll-mt-20 is the bar's height, so a jump
    // never lands with the heading under the bar.
    <nav ref={ref} className="sticky -top-5 z-10 -mx-5 mt-2 bg-panel px-5 pt-4 pb-2">
      <div className="flex gap-1 overflow-x-auto rounded-xs bg-tint p-1 whitespace-nowrap">
        {SECTIONS.map(([id, label]) => (
          <a
            key={id}
            href={`#${id}`}
            aria-current={id === active ? 'true' : undefined}
            onClick={(e) => {
              e.preventDefault() // keep the URL (?bridge=...) and App's view as they are
              document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
            }}
            className={`rounded-xs px-3 py-1.5 text-[15px] font-medium no-underline ${
              id === active ? 'bg-on-surface text-panel' : 'text-on-surface hover:bg-on-surface/10'
            }`}
          >
            {label}
          </a>
        ))}
      </div>
    </nav>
  )
}

function jointRow(j: Joint, modePr: number): MotorRow {
  return {
    ...j,
    notAngle: modePr === MODE_AB && PR_LINKAGE_SLOTS.has(j.slot),
  }
}

/** pressureHand: the hand the 3D view's pressure view is on (App owns it; the hands section toggles it). */
type Props = PanelProps & { pressureHand: Side | null; onPressureHand: (side: Side | null) => void }

export function TelemetryPanel({ open, view, pressureHand, onPressureHand }: Props) {
  // The sparklines' history keeps filling while the panel is hidden, so they have no hole on return.
  const history = useHistory(view.latest)
  // Hidden (its pane isn't in the current layout): keep handing PanelBody the last view it showed.
  // Same props = React skips it (memo), so a hidden panel costs nothing per message.
  const shown = useRef(view)
  if (open) shown.current = view
  return (
    <Panel title="Telemetry">
      <PanelBody view={shown.current} history={history} pressureHand={pressureHand} onPressureHand={onPressureHand} />
    </Panel>
  )
}

const PanelBody = memo(function PanelBody({ view, history, pressureHand, onPressureHand }: {
  view: BridgeView
  history: History
} & Pick<Props, 'pressureHand' | 'onPressureHand'>) {
  const snap = view.latest?.snapshot
  const allFindings = view.latest?.checkup.findings
  const findings = useMemo(() => indexFindings(allFindings ?? []), [allFindings])
  const body = snap?.body
  const source = sourceOf(view)

  return (
    <>
      {/* The tiles share the full row in equal parts (auto-fit: they wrap, still filling each row, when the panel is narrow). */}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-2">
        <div className={`rounded-xs p-4 text-center ${SOURCE[source].box}`}>
          <div className="text-placeholder">Source</div>
          <div className={`mt-1 flex items-center justify-center gap-2 text-[22px] leading-tight font-medium ${SOURCE[source].text}`}>
            <span className={`size-2.5 rounded-full ${SOURCE[source].dot}`} aria-hidden />
            {SOURCE[source].word}
          </div>
        </div>
        {metrics(view).map((m) => (
          <div key={m.label} title={m.title} className="rounded-xs bg-tint p-4 text-center">
            <div className="text-placeholder">{m.label}</div>
            <div className="mt-1 text-[22px] leading-tight text-on-surface tabular-nums">{m.value}</div>
          </div>
        ))}
      </div>

      <SectionNav />

      {!snap ? (
        <p className="mt-6 text-sm text-placeholder">No snapshot from the bridge yet.</p>
      ) : (
        <>
          <Section id="tm-topics" title="Topics">
            <TopicsTable snap={snap} findings={findings} history={history} />
          </Section>

          <Section
            id="tm-joints"
            title={`Joints${body ? ` (${body.joints.length})` : ''}`}
            aside={
              body && (
                <>
                  {body.mode_pr === MODE_AB ? 'AB mode: ankle and waist q are raw motor positions' : 'PR mode'} · mode_machine {body.mode_machine}
                  <Unknown title={guessTitle('modeMachine')} />
                </>
              )
            }
          >
            {body ? (
              <JointsTable rows={body.joints.map((j) => jointRow(j, body.mode_pr))} findings={findings} />
            ) : (
              <p className="text-sm text-placeholder">No lowstate message yet.</p>
            )}
          </Section>

          <Section id="tm-imus" title="IMUs">
            <ImuTable pelvis={body?.imu ?? null} torso={snap.torso_imu} findings={findings} />
          </Section>

          <Section id="tm-battery" title="Battery">
            <BatteryCard battery={snap.battery} findings={findings} history={history} />
          </Section>

          <Section id="tm-board" title="Main board">
            <BoardCard board={snap.board} />
          </Section>

          <Section id="tm-fsm" title="FSM">
            <FsmCard fsm={snap.fsm} />
          </Section>

          <Section id="tm-hands" title="Hands">
            <HandsSection hands={snap.hands} findings={findings} pressureHand={pressureHand} onPressureHand={onPressureHand} />
          </Section>
        </>
      )}

      {snap && (
        <Section id="tm-unknowns" title="Unknowns" aside="guesses to check, not verdicts · easiest test first; steps 1 to 3 fit in one recording">
          <UnknownsTable snap={snap} />
        </Section>
      )}
    </>
  )
})
