// How a view stays loaded while the layout changes: the view is drawn once, in App.tsx, and only
// *placed* over its pane.
//
//   const slots = useSlots()                  // once, in App.tsx
//   slots.switching()                         // just before changing the layout: the next move glides
//   <Workspace layout={layout} slots={slots} />        // each pane registers its empty body here
//   <Pinned id="robot" slots={slots} host={mainRef}>   // drawn over the "robot" pane, wherever it is
//     <RobotView ... />
//   </Pinned>
//
// Why not put the views inside the panes: switching layouts rebuilds the panes, and React would throw
// away whatever was inside them. The 3D robot would reload its model, the Checkup episode log and the
// Telemetry sparklines would start empty. A Pinned view is never thrown away; with no pane for it in
// the current layout it is hidden (or, for the robot, fills the screen as on Home).
//
// On a layout change a view that stays on screen glides to its new place, and one that appears fades
// in. Dragging a gap or resizing the window moves views at once (gliding would lag behind the pointer).

import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from 'react'
import type { PaneId } from './layouts'

export const GLIDE_MS = 450
const EASE = 'cubic-bezier(0.33, 1, 0.68, 1)' // the same easing as the robot camera's moves
const FADE_MS = 300

/** Where each pane's body is on screen right now, and who to tell when that changes. */
export type Slots = {
  get: (id: PaneId) => HTMLElement | undefined
  set: (id: PaneId, element: HTMLElement | null) => void
  moved: () => void // a pane changed size or place (gap dragged, window resized, layout switched)
  subscribe: (listener: () => void) => () => void
  switching: () => void // the layout is about to change: moves in the next GLIDE_MS glide
  isSwitching: () => boolean
}

export function useSlots(): Slots {
  const [slots] = useState<Slots>(() => {
    const elements = new Map<PaneId, HTMLElement>()
    const listeners = new Set<() => void>()
    let switchUntil = 0
    const moved = () => listeners.forEach((listener) => listener())
    return {
      get: (id) => elements.get(id),
      set: (id, element) => {
        if (element) elements.set(id, element)
        else elements.delete(id)
        moved()
      },
      moved,
      subscribe: (listener) => {
        listeners.add(listener)
        return () => listeners.delete(listener)
      },
      switching: () => {
        switchUntil = performance.now() + GLIDE_MS
      },
      isSwitching: () => performance.now() < switchUntil,
    }
  })
  return slots
}

type Rect = { left: number; top: number; width: number; height: number }
type Place = { rect: Rect | null; glide: boolean } // rect null: no pane, hidden

type Props = {
  id: PaneId
  slots: Slots
  host: RefObject<HTMLElement | null> // the element both the panes and this view are positioned in (<main>)
  whenNoPane: 'fill' | 'hide' // no pane for it in this layout: fill the host (the robot on Home) or hide
  children: ReactNode
}

export function Pinned({ id, slots, host, whenNoPane, children }: Props) {
  const [place, setPlace] = useState<Place>({ rect: null, glide: false })
  const [fading, setFading] = useState(false) // just appeared: drawn see-through, then faded in
  const frame = useRef(0)

  // Measured right after the layout renders (before the browser paints), then whenever a pane moves.
  // Several moves in one frame (a gap being dragged) are measured once.
  useLayoutEffect(() => {
    const measure = () => {
      const outer = host.current
      if (!outer) return
      const o = outer.getBoundingClientRect()
      const slot = slots.get(id)
      let rect: Rect | null = null
      if (slot) {
        const s = slot.getBoundingClientRect()
        rect = { left: s.left - o.left, top: s.top - o.top, width: s.width, height: s.height }
      } else if (whenNoPane === 'fill') {
        rect = { left: 0, top: 0, width: o.width, height: o.height }
      }
      setPlace((prev) => {
        if (prev.rect && rect && sameRect(prev.rect, rect)) return prev
        // Glide only from somewhere on screen to somewhere on screen, during a layout change.
        return { rect, glide: prev.rect !== null && rect !== null && slots.isSwitching() }
      })
    }
    measure()
    const unsubscribe = slots.subscribe(() => {
      cancelAnimationFrame(frame.current)
      frame.current = requestAnimationFrame(measure)
    })
    return () => {
      unsubscribe()
      cancelAnimationFrame(frame.current)
    }
  }, [id, slots, host, whenNoPane])

  // The host itself resizing (the browser window) moves every pane.
  useEffect(() => {
    const outer = host.current
    if (!outer) return
    const observer = new ResizeObserver(() => slots.moved())
    observer.observe(outer)
    return () => observer.disconnect()
  }, [host, slots])

  // Appearing: one frame see-through, then the opacity transition fades it in.
  const visible = place.rect !== null
  const wasVisible = useRef(visible)
  useLayoutEffect(() => {
    if (visible && !wasVisible.current) {
      setFading(true)
      const raf = requestAnimationFrame(() => requestAnimationFrame(() => setFading(false)))
      wasVisible.current = visible
      return () => cancelAnimationFrame(raf)
    }
    wasVisible.current = visible
  }, [visible])

  if (!place.rect) {
    // Hidden views keep the host's size, so whatever measures itself inside them stays sensible.
    return <div aria-hidden className="invisible absolute inset-0">{children}</div>
  }
  const glide = place.glide ? `, left ${GLIDE_MS}ms ${EASE}, top ${GLIDE_MS}ms ${EASE}, width ${GLIDE_MS}ms ${EASE}, height ${GLIDE_MS}ms ${EASE}` : ''
  const style: CSSProperties = { ...place.rect, opacity: fading ? 0 : 1, transition: `opacity ${FADE_MS}ms ease-out${glide}` }
  return <div className="absolute overflow-hidden" style={style}>{children}</div>
}

function sameRect(a: Rect, b: Rect): boolean {
  return a.left === b.left && a.top === b.top && a.width === b.width && a.height === b.height
}
