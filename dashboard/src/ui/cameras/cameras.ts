// The robot's cameras, as served by the camera relay (bridge/camera_relay/relay.py, port 8090 on the
// Thor), and which of them the floating camera window shows. One hook, called once in App.tsx:
//
//   const cameras = useCameraWindow()
//   cameras.toggleWindow()      // the bottom bar's camera button: open with the last pick, or close
//   cameras.toggle('head/0')    // one camera on/off (later also the controller's L1/R1/L2/R2 taps)
//   relayUrl(address.url)       // http://<the bridge's host>:8090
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
const DEFAULT_PICK: CameraName[] = ['head/0', 'head/1']

/** The relay's address: the same host as the bridge (the relay runs next to it), port 8090. */
export function relayUrl(bridgeUrl: string): string {
  const host = new URL(bridgeUrl).hostname // bridgeUrl was validated before it got here
  return `http://${host.includes(':') ? `[${host}]` : host}:${RELAY_PORT}` // IPv6 hosts need brackets
}

export type CameraWindow = {
  open: boolean
  shown: CameraName[] // in CAMERAS order; the window closes when the last one is turned off
  toggleWindow: () => void
  toggle: (name: CameraName) => void
  close: () => void
}

function readPick(): CameraName[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(PICK_KEY) ?? 'null')
    if (Array.isArray(saved)) {
      const pick = CAMERAS.map((c) => c.name).filter((name) => saved.includes(name))
      if (pick.length > 0) return pick
    }
  } catch {
    // storage blocked or junk saved: the default pick
  }
  return DEFAULT_PICK
}

function writePick(pick: CameraName[]) {
  try {
    localStorage.setItem(PICK_KEY, JSON.stringify(pick))
  } catch {
    // not remembered; fine
  }
}

export function useCameraWindow(): CameraWindow {
  // The pick is remembered in this browser; whether the window is open is not, so loading the page
  // never starts a camera by itself.
  const [pick, setPick] = useState(readPick)
  const [open, setOpen] = useState(false)

  const remember = (next: CameraName[]) => {
    setPick(next)
    if (next.length > 0) writePick(next) // keep the last non-empty pick for the next open
  }

  return {
    open,
    shown: open ? pick : [],
    toggleWindow: () => setOpen(!open),
    toggle: (name) => {
      if (!open) {
        // Window closed: open it with just this camera.
        remember([name])
        setOpen(true)
        return
      }
      const next = pick.includes(name)
        ? pick.filter((n) => n !== name)
        : CAMERAS.map((c) => c.name).filter((n) => n === name || pick.includes(n))
      if (next.length === 0) setOpen(false)
      else remember(next)
    },
    close: () => setOpen(false),
  }
}
