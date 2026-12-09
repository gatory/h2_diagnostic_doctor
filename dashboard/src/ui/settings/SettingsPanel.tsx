// The Settings tab: the bridge address, the command key, the theme, and what the connection is doing
// right now. The address logic is in settings.ts and the key's in commandKey.ts (both hooks called once
// in App.tsx); this only draws them.

import type { ReactNode } from 'react'
import { PROTOCOL } from '../../bridge/protocol'
import type { BridgeView } from '../../bridge/useBridge'
import type { Theme } from '../../robot/backdrop'
import { Panel, type PanelProps } from '../Panel'
import { AddressField } from './AddressField'
import { CommandKeyField } from './CommandKeyField'
import type { CommandKey } from './commandKey'
import { Row, Segmented, type Option } from './controls'
import type { BridgeAddress } from './settings'

type SettingsProps = PanelProps & {
  address: BridgeAddress
  commandKey: CommandKey
  theme: Theme
  onTheme: (theme: Theme) => void
}

const STATE_WORD = { connecting: 'Connecting…', open: 'Connected', closed: 'Disconnected, retrying' } as const
const THEMES: Option<Theme>[] = [
  { value: 'dark', label: 'Dark' },
  { value: 'light', label: 'Light' },
]

export function SettingsPanel({ open, view, address, commandKey, theme, onTheme }: SettingsProps) {
  return (
    <Panel open={open} title="Settings">
      <div className="grid max-w-[640px] gap-8">
        <Section title="Bridge">
          <AddressField address={address} />
        </Section>
        <Section title="Commands">
          <CommandKeyField commandKey={commandKey} controls={view.latest?.controls} />
        </Section>
        <Section title="Appearance">
          <Row label="Theme">
            <Segmented label="Theme" value={theme} options={THEMES} onChange={onTheme} />
          </Row>
        </Section>
        <Section title="Connection">
          <ConnectionInfo view={view} />
        </Section>
      </div>
    </Panel>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mt-0 mb-3 text-xs font-medium tracking-wider text-placeholder uppercase">{title}</h3>
      {children}
    </section>
  )
}

/** Values only: the dashboard shows what's happening, it doesn't judge it. */
function ConnectionInfo({ view }: { view: BridgeView }) {
  const { state, latest, url, receivedHz, bridgeProtocol } = view
  const rows: { label: string; value: string }[] = [
    { label: 'State', value: STATE_WORD[state] },
    { label: 'Address', value: url || '—' },
    { label: 'Source', value: latest ? (latest.source === 'live' ? 'Live robot' : 'Replay') : '—' },
    { label: 'Received', value: `${receivedHz.toFixed(1)} snapshots/s` },
    { label: 'Message format', value: formatWords(bridgeProtocol) },
  ]
  // The client drops every snapshot from a bridge with another format version (PROTOCOL): say so, or it
  // looks like a healthy connection with no data.
  const mismatch = bridgeProtocol !== null && bridgeProtocol !== PROTOCOL
  return (
    <div className="grid gap-3">
      <dl className="m-0 grid grid-cols-[120px_1fr] gap-x-4 gap-y-2">
        {rows.map((r) => (
          <div key={r.label} className="contents">
            <dt className="text-placeholder">{r.label}</dt>
            <dd className="m-0 font-mono text-sm break-all text-on-surface">{r.value}</dd>
          </div>
        ))}
      </dl>
      {mismatch && (
        <p role="alert" className="m-0 text-sm text-on-surface">
          The bridge sends message format version {bridgeProtocol}, but this page reads version {PROTOCOL}, so
          its snapshots are ignored. Update whichever is older.
        </p>
      )}
    </div>
  )
}

/** The format version this page reads (PROTOCOL), and whether the bridge sends the same one. */
function formatWords(bridgeProtocol: number | null): string {
  if (bridgeProtocol === null) return `version ${PROTOCOL} (nothing received from the bridge yet)`
  if (bridgeProtocol === PROTOCOL) return `version ${PROTOCOL}, same as the bridge`
  return `this page reads version ${PROTOCOL}, the bridge sends version ${bridgeProtocol}`
}
