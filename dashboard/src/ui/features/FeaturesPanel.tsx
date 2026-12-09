// The Features tab: controls for the robot's abilities (bridge/features/), sent as commands through the
// bridge. One section per feature; for now only the speaker volume and light strip.
// The values shown come from the bridge's snapshot (`controls`), never from what this page last asked.
//
// Commands need three things, and the panel says which is missing: a connection, a live bridge that
// takes commands (H2_COMMAND_KEY set on it), and the same key saved in Settings. Until then the
// controls show the values but are greyed out.

import type { BridgeClient } from '../../bridge/BridgeClient'
import type { Controls } from '../../bridge/protocol'
import type { BridgeView } from '../../bridge/useBridge'
import { Panel, type PanelProps } from '../Panel'
import { FeatureSection } from './parts'
import type { CommandContext } from './useCommand'
import { VoiceSection } from './VoiceSection'

type FeaturesProps = PanelProps & { client: BridgeClient | null; commandKey: string | null }

export function FeaturesPanel({ open, view, client, commandKey }: FeaturesProps) {
  const controls = view.latest?.controls ?? null
  const why = whyOff(view, controls, commandKey)
  const ctx: CommandContext = { client, commandKey, ready: why === null }

  return (
    <Panel open={open} title="Features">
      <div className="grid max-w-[760px] gap-6">
        {why && (
          <p role="status" className="m-0 rounded-xs bg-tint px-4 py-3 text-sm text-on-surface">
            {why}
          </p>
        )}
        {controls && (
          <div>
            <FeatureSection title="Speaker and light" aside={controls.busy ? `${controls.busy} command(s) on the bridge…` : undefined}>
              <VoiceSection ctx={ctx} controls={controls} />
            </FeatureSection>
          </div>
        )}
      </div>
    </Panel>
  )
}

/** Why the controls are off, in words; null when commands can be sent. */
function whyOff(view: BridgeView, controls: Controls | null, commandKey: string | null): string | null {
  if (view.state !== 'open') return 'Not connected to the bridge.'
  if (!view.latest) return 'Waiting for the bridge’s first message…'
  if (!controls) return 'This bridge doesn’t take commands (it’s older than the Features tab, or a replay).'
  if (!controls.enabled) return `The bridge takes no commands: ${controls.off_reason ?? 'off'}.`
  if (!commandKey) return 'Add the command key in Settings to use these controls.'
  return null
}
