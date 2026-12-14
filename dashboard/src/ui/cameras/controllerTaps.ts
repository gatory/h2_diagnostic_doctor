// Camera toggles from the robot's hand-held controller: L1 / R1 = left / right eye, L2 / R2 = left /
// right wrist. Read-only: the dashboard only watches the buttons (snapshot.remote, from the bridge);
// it sends nothing to the robot, and the robot still reacts to every press in its own way.
//
// Only a clean tap counts: one of those buttons pressed and released within TAP_MAX_MS, with no other
// button pressed at any point in between. Unitree uses the same buttons to start combos (L2 + B,
// L1 + A, ...); holding L2 to start one must not flip a camera.
//
//   useControllerTaps(client, CONTROLLER_TOGGLE, onCameraTap)   // in App.tsx: show that camera big

import { useEffect, useRef } from 'react'
import type { BridgeClient } from '../../bridge/BridgeClient'
import type { CameraName } from './cameras'

/** On since 2026-12-10: the H2 manual lists no function for L1, R1, L2 or R2 pressed alone (only in
 *  combos, which never count as a tap here). Set false to turn the controller toggle off. */
export const CONTROLLER_TOGGLE = true

export const TAP_MAX_MS = 500

export const TAP_CAMERAS: Record<string, CameraName> = {
  L1: 'head/0',
  R1: 'head/1',
  L2: 'wrist/0',
  R2: 'wrist/1',
}

/** Where a tap stands: the one button down so far (null: none), since when, and whether it's spoiled. */
export type TapState = { button: string | null; downAt: number; spoiled: boolean }
export const NO_TAP: TapState = { button: null, downAt: 0, spoiled: false }

/** One controller reading -> the next state, and the button tapped (only on release, else null).
 *  Pure, so the rules above can be checked without a robot. */
export function stepTap(state: TapState, held: readonly string[], nowMs: number): [TapState, string | null] {
  if (held.length === 0) {
    // Released: a tap if it was one button, nothing else joined in, and it was quick.
    const tapped = state.button !== null && !state.spoiled && nowMs - state.downAt <= TAP_MAX_MS
    return [NO_TAP, tapped ? state.button : null]
  }
  if (state.button === null) {
    // First press: a candidate only if it's alone (two buttons at once is a combo).
    return [{ button: held[0], downAt: nowMs, spoiled: held.length > 1 }, null]
  }
  // Still down: spoiled once any other button joins (until everything is released).
  const spoiled = state.spoiled || held.length > 1 || held[0] !== state.button
  return [{ ...state, spoiled }, null]
}

/** Calls onTap(camera) on each clean tap of L1/R1/L2/R2, from live snapshots only (never a replay).
 *  Subscribes to the client directly: every message, not the panels' few-times-a-second view,
 *  or a short tap could fall between two looks. */
export function useControllerTaps(
  client: BridgeClient | null,
  enabled: boolean,
  onTap: (camera: CameraName) => void,
) {
  const onTapRef = useRef(onTap) // the newest callback, without re-subscribing on every render
  onTapRef.current = onTap

  useEffect(() => {
    if (!client || !enabled) return
    let state = NO_TAP
    let seen: unknown = null
    return client.subscribe(() => {
      const message = client.latest
      if (!message || message === seen) return // a connection change, or no new message
      seen = message
      const remote = message.snapshot.remote
      if (message.source !== 'live' || !remote?.connected) {
        state = NO_TAP
        return
      }
      const [next, tapped] = stepTap(state, remote.buttons, performance.now())
      state = next
      const camera = tapped ? TAP_CAMERAS[tapped] : undefined
      if (camera) onTapRef.current(camera)
    })
  }, [client, enabled])
}
