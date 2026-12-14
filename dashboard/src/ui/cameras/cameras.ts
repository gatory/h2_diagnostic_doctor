// The robot's cameras, as served by the camera relay (bridge/camera_relay/relay.py, port 8090 on the
// Thor), and which of them the Cameras pane shows. One hook, called once in App.tsx:
//
//   const cameras = useCameras()
//   cameras.on, cameras.main     // the cameras turned on, and the one shown big
//   cameras.toggle('wrist/0')    // a chip: on (and big) / off
//   cameras.show('head/1')       // on and big: a thumbnail clicked, or the controller's L1/R1/L2/R2 tap
//   relayUrl(address.url)        // http://<the bridge's host>:8090
//
// Video never goes through the bridge: the browser loads each camera straight from the relay with an
// <img>, and the relay runs a camera only while an <img> is loading it.

import { useState } from 'react'

export const RELAY_PORT = 8090 // --port default in bridge/camera_relay/relay.py

// 0 = the robot's left, 1 = its right, for both the head eyes and the wrists (tested on the robot
// 2026-12-10, docs/cameras.md). Left first, so the two eyes sit the way the robot sees.
export const CAMERAS = [
  { name: 'head/0', label: 'Left eye', aspect: 'aspect-[640/496]' },
  { name: 'head/1', label: 'Right eye', aspect: 'aspect-[640/496]' },
  { name: 'wrist/0', label: 'Left wrist', aspect: 'aspect-[640/480]' },
  { name: 'wrist/1', label: 'Right wrist', aspect: 'aspect-[640/480]' },
] as const
export type CameraName = (typeof CAMERAS)[number]['name']

const PICK_KEY = 'h2-doctor.cameras.pick'
const MAIN_KEY = 'h2-doctor.cameras.main'
const DEFAULT_PICK: CameraName[] = ['head/0', 'head/1']

/** The relay's address: the same host as the bridge (the relay runs next to it), port 8090. */
export function relayUrl(bridgeUrl: string): string {
  const host = new URL(bridgeUrl).hostname // bridgeUrl was validated before it got here
  return `http://${host.includes(':') ? `[${host}]` : host}:${RELAY_PORT}` // IPv6 hosts need brackets
}

export type Cameras = {
  on: CameraName[] // in CAMERAS order; may be empty
  main: CameraName | null // the big one: always one of `on`, null when none is on
  toggle: (name: CameraName) => void
  show: (name: CameraName) => void
}

const ORDER = CAMERAS.map((c) => c.name)

function readPick(): CameraName[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(PICK_KEY) ?? 'null')
    if (Array.isArray(saved)) return ORDER.filter((name) => saved.includes(name))
  } catch {
    // storage blocked or junk saved: the default pick
  }
  return DEFAULT_PICK
}

function readMain(on: CameraName[]): CameraName | null {
  try {
    const saved = localStorage.getItem(MAIN_KEY)
    const found = on.find((name) => name === saved)
    if (found) return found
  } catch {
    // storage blocked: the first one
  }
  return on[0] ?? null
}

function remember(on: CameraName[], main: CameraName | null) {
  try {
    localStorage.setItem(PICK_KEY, JSON.stringify(on))
    if (main) localStorage.setItem(MAIN_KEY, main)
  } catch {
    // not remembered; fine
  }
}

export function useCameras(): Cameras {
  // Which cameras are on is remembered in this browser. A camera only streams while the Cameras pane
  // is on screen (CameraDeck.tsx), so loading the page never starts one by itself.
  const [state, setState] = useState(() => {
    const on = readPick()
    return { on, main: readMain(on) }
  })
  const update = (on: CameraName[], main: CameraName | null) => {
    remember(on, main)
    setState({ on, main })
  }

  return {
    ...state,
    toggle: (name) => {
      if (state.on.includes(name)) {
        const on = state.on.filter((n) => n !== name)
        update(on, state.main === name ? (on[0] ?? null) : state.main)
      } else {
        update(ORDER.filter((n) => n === name || state.on.includes(n)), name)
      }
    },
    show: (name) => update(ORDER.filter((n) => n === name || state.on.includes(n)), name),
  }
}
