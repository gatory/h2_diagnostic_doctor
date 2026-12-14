// The Camera health view: what the camera relay measured for each camera (snapshot.cameras: pictures
// a second, size, frozen or not, how long ago) and checkup's `cameras` rule verdicts on them.
// It judges nothing itself: a row takes green/amber/red only from a checkup finding on that camera.
// Only with `server live --relay`; otherwise it says how to turn the camera check on.

import type { ReactNode } from 'react'
import type { CameraHealth, Finding } from '../../bridge/protocol'
import { Panel, type PanelProps } from '../Panel'
import { STATUS_EDGE, STATUS_TEXT } from '../styles'

const RULE = 'cameras' // checkup/rules/cameras.py; its subjects are the cameras' labels and "camera relay"
const ORDER = ['head/0', 'head/1', 'wrist/0', 'wrist/1']

export function CameraHealthPanel({ view }: PanelProps) {
  const latest = view.latest
  const cameras = latest?.snapshot.cameras
  const findings = (latest?.checkup.findings ?? []).filter((f) => f.rule === RULE)
  const relayFinding = findings.find((f) => f.subject === 'camera relay')

  if (!latest) return <Panel title="Camera health"><p className="m-0 text-placeholder">No snapshot from the bridge yet.</p></Panel>
  if (latest.source !== 'live') {
    return <Panel title="Camera health"><p className="m-0 text-placeholder">A replay: camera health comes from the live robot only.</p></Panel>
  }
  if (!cameras) {
    return (
      <Panel title="Camera health">
        <p className="m-0 text-placeholder">
          The camera check is off. Start the bridge with <code>--relay</code> (<code>h2-doctor server live --relay</code>),
          with the camera relay running on the Thor.
        </p>
      </Panel>
    )
  }

  const sorted = [...cameras.cameras].sort((a, b) => ORDER.indexOf(a.name) - ORDER.indexOf(b.name))
  return (
    <Panel title="Camera health">
      <div className="grid gap-2">
        <Row label="Camera relay" finding={relayFinding}>
          {cameras.reachable ? `answering · checked ${age(cameras.age_s)}` : `can't be asked: ${cameras.error ?? 'no answer'}`}
        </Row>
        {sorted.length === 0 && <p className="m-0 text-sm text-placeholder">No camera checked yet.</p>}
        {sorted.map((camera) => (
          <Row key={camera.name} label={capitalise(camera.label)} finding={worst(findings.filter((f) => f.subject === camera.label))}>
            {facts(camera)}
          </Row>
        ))}
      </div>
    </Panel>
  )
}

function Row({ label, finding, children }: { label: string; finding: Finding | undefined; children: ReactNode }) {
  return (
    <div className={`rounded-xs border-l-[3px] bg-tint px-3 py-2 ${finding ? STATUS_EDGE[finding.status] : 'border-l-transparent'}`}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="font-medium text-on-surface">{label}</span>
        <span className="text-sm text-placeholder">{children}</span>
      </div>
      {finding && <div className={`mt-1 text-sm ${STATUS_TEXT[finding.status]}`}>{finding.message}</div>}
    </div>
  )
}

/** The relay's numbers in words; never a verdict. */
function facts(c: CameraHealth): string {
  if (!c.ok) return c.error ? `no picture: ${c.error}` : 'no picture'
  const parts = [
    c.fps !== null ? `${c.fps.toFixed(1)}${c.requested_fps ? ` / ${c.requested_fps}` : ''} fps` : null,
    c.width && c.height ? `${c.width}×${c.height}` : null,
    c.frozen ? 'frozen' : null,
    c.watched ? 'live' : c.age_s !== null ? `checked ${age(c.age_s)}` : null,
  ]
  return parts.filter(Boolean).join(' · ')
}

const RANK = { fail: 3, warn: 2, 'no data': 1, pass: 0 } as const
function worst(findings: Finding[]): Finding | undefined {
  return findings.reduce<Finding | undefined>((a, b) => (!a || RANK[b.status] > RANK[a.status] ? b : a), undefined)
}

function age(seconds: number): string {
  return seconds < 60 ? `${Math.round(seconds)} s ago` : `${Math.round(seconds / 60)} min ago`
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}
