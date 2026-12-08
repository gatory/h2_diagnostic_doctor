// The last minute of a few values, for the sparklines. The bridge only sends the newest snapshot, so the
// history is kept here in the browser: one sample per snapshot the panel sees (about 4 a second).
// It starts empty when the page loads. Display only.

import { useRef } from 'react'
import type { SnapshotMessage } from '../../bridge/protocol'

const KEEP = 240 // samples: about 60 s at the panel's 4 updates a second

export type History = Map<string, (number | null)[]>

function sample(message: SnapshotMessage): Record<string, number | null> {
  const snap = message.snapshot
  const out: Record<string, number | null> = {}
  for (const t of Object.values(snap.topics)) out[`hz:${t.name}`] = t.hz
  out['battery.current'] = snap.battery?.current ?? null
  out['battery.volts'] = snap.battery?.volts ?? null
  return out
}

/** Adds each new snapshot to the history and returns it. The same Map every time: it is changed in place. */
export function useHistory(latest: SnapshotMessage | null): History {
  const ref = useRef<{ last: SnapshotMessage | null; series: History }>({ last: null, series: new Map() })
  const state = ref.current
  if (latest && latest !== state.last) {
    state.last = latest
    for (const [key, value] of Object.entries(sample(latest))) {
      let list = state.series.get(key)
      if (!list) state.series.set(key, (list = []))
      list.push(value)
      if (list.length > KEEP) list.shift()
    }
  }
  return state.series
}
