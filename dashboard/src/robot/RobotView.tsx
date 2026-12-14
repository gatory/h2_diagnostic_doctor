// React wrapper for RobotScene: mounts it in a div, shows loading/error over it, and passes on
// what React knows: panel state (camera framing), theme, checkup's findings (tags), and every
// bridge message (pose, tilt, and the gear -> gantry stage). Esc is handled in App.

import { useEffect, useRef, useState, type RefObject } from 'react'
import type { BridgeClient } from '../bridge/BridgeClient'
import type { Finding } from '../bridge/protocol'
import type { Theme } from './backdrop'
import type { Side } from './dexHands'
import { RobotScene, type SceneStatus } from './RobotScene'
import { START, nextStage } from './stage'

const OVERLAY = 'pointer-events-none absolute inset-0 grid place-items-center text-placeholder'

type Props = {
  panelOpen: boolean
  pressureHand: Side | null // the hand the pressure view is on (Telemetry tab), or null
  client: BridgeClient | null
  theme: Theme
  findings: Finding[]
  dimmed: boolean // bridge offline: grey the robot out, so a stale pose doesn't look live
  simulation: string | null // what on the robot isn't live (Mime's arm), shown as a Simulation tag; null: all live
  sceneRef: RefObject<RobotScene | null> // for the overlay: focusSubject() from the banner's list
  onFps: (fps: number) => void
  onFocus: (subject: string | null) => void
}

export function RobotView({ panelOpen, pressureHand, client, theme, findings, dimmed, simulation, sceneRef, onFps, onFocus }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const [status, setStatus] = useState<SceneStatus>({ state: 'loading' })
  // The callbacks can change every render; the scene keeps calling the newest ones.
  const callbacks = useRef({ onFps, onFocus })
  callbacks.current = { onFps, onFocus }

  useEffect(() => {
    const created = new RobotScene(container.current!, setStatus, {
      theme,
      onFps: (fps) => callbacks.current.onFps(fps),
      onFocus: (subject) => callbacks.current.onFocus(subject),
    })
    sceneRef.current = created
    return () => {
      created.dispose() // StrictMode mounts twice in dev: the first scene is disposed
      if (sceneRef.current === created) sceneRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- created once; theme changes go through setTheme
  }, [])

  useEffect(() => sceneRef.current?.setPanelOpen(panelOpen), [panelOpen, sceneRef])
  // After setPanelOpen: leaving the tab reframes first, then this only turns the glows off.
  useEffect(() => sceneRef.current?.setPressureView(pressureHand), [pressureHand, sceneRef])
  useEffect(() => sceneRef.current?.setTheme(theme), [theme, sceneRef])
  useEffect(() => sceneRef.current?.setFindings(findings), [findings, sceneRef])

  // Every message goes straight to the scene, not through React state: 30 poses a second
  // shouldn't re-render the page.
  useEffect(() => {
    if (!client) return
    let stage = START // lives as long as this client: the page load is the session start
    return client.subscribe(() => {
      const snapshot = client.latest?.snapshot
      const body = snapshot?.body
      if (body?.joints) sceneRef.current?.setPose(body.joints)
      if (body?.imu) sceneRef.current?.setTilt(body.imu.rpy) // pelvis IMU
      if (snapshot?.hands) sceneRef.current?.setHands(snapshot.hands)
      const next = nextStage(stage, snapshot?.fsm?.gear)
      // Animate only a change seen while watching; the first stage is jumped to.
      if (next.stage) sceneRef.current?.setStage(next.stage, stage.stage !== null)
      stage = next
    })
  }, [client, sceneRef])

  return (
    // [&_canvas]: style the <canvas> three.js adds inside this div. Offline: grey and dim it,
    // so a stale pose doesn't look live.
    <div
      ref={container}
      className={`absolute inset-0 overflow-hidden [&_canvas]:transition-[filter] [&_canvas]:duration-500
        ${dimmed ? '[&_canvas]:brightness-55 [&_canvas]:grayscale' : ''}`}
    >
      {status.state === 'loading' && <div className={OVERLAY}>Loading H2 model…</div>}
      {status.state === 'error' && <div className={`${OVERLAY} text-on-surface`}>{status.message}</div>}
      {simulation && (
        <div className="pointer-events-none absolute top-3 left-3 flex items-center gap-2 text-sm text-on-surface">
          <SimulationTag />
          <span className="text-placeholder">{simulation}</span>
        </div>
      )}
    </div>
  )
}

/** "Simulation": part of what's drawn isn't the robot's data. Neutral, like the bottom bar's "Live":
 *  green/amber/red are checkup's. */
export function SimulationTag() {
  return (
    <span className="rounded-xs border border-on-surface/40 bg-on-surface/10 px-2 py-px text-xs font-semibold tracking-wider text-on-surface uppercase">
      Simulation
    </span>
  )
}
