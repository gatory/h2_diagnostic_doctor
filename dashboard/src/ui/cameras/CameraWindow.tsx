// The floating camera window: drawn over every tab, dragged by its title bar, made wider or narrower
// from its bottom-right corner (width only: the height follows the pictures; the width is remembered). Each picked camera is one tile, an <img> loading the relay's MJPEG stream.
//
// A tile's <img> exists only while the window is open and that camera is picked. Removing it closes
// the connection, and the relay then stops that camera. Neutral colours only: this window shows
// pictures, not verdicts.

import { VideoCamera, X } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { HUD_BOX } from '../styles'
import { CAMERAS, type CameraName, type CameraWindow as CameraWindowState } from './cameras'

type Props = { cameras: CameraWindowState; relay: string }
type Pos = { x: number; y: number } // top-left corner, in px from the top-left of <main>

const EDGE = 8 // keep at least this much of the window inside <main> while dragging
const WIDTH_KEY = 'h2-doctor.cameras.width'

function readWidth(): number | null {
  try {
    const saved = Number(localStorage.getItem(WIDTH_KEY))
    return saved >= 320 ? saved : null // nothing or junk saved: the default width (half the screen)
  } catch {
    return null
  }
}

export function CameraWindow({ cameras, relay }: Props) {
  const boxRef = useRef<HTMLDivElement>(null)
  const drag = useRef<{ dx: number; dy: number } | null>(null)
  const [pos, setPos] = useState<Pos | null>(null) // null: not dragged yet, sits at its default corner
  const [width] = useState(readWidth) // the width it opens with; resizing changes the element itself

  // Remember the width after the user resizes (the browser's resize corner changes style.width).
  useEffect(() => {
    const box = boxRef.current
    if (!box) return
    let timer = 0
    const observer = new ResizeObserver(() => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        if (!box.style.width) return // not resized by hand yet: keep following the default
        try {
          localStorage.setItem(WIDTH_KEY, String(Math.round(box.offsetWidth)))
        } catch {
          // not remembered; fine
        }
      }, 300)
    })
    observer.observe(box)
    return () => {
      observer.disconnect()
      window.clearTimeout(timer)
    }
  }, [cameras.open])

  if (!cameras.open) return null

  // Dragging: the title bar captures the pointer, so moves keep coming even when the pointer is
  // briefly outside the bar. The window is clamped so it can't be lost past an edge of <main>.
  const onDown = (event: PointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('button')) return // the chips and the close button
    const box = boxRef.current
    if (!box) return
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { dx: event.clientX - box.offsetLeft, dy: event.clientY - box.offsetTop }
  }
  const onMove = (event: PointerEvent<HTMLDivElement>) => {
    const box = boxRef.current
    const parent = box?.offsetParent as HTMLElement | null
    if (!drag.current || !box || !parent) return
    const maxX = parent.clientWidth - box.offsetWidth - EDGE
    const maxY = parent.clientHeight - box.offsetHeight - EDGE
    setPos({
      x: Math.max(EDGE, Math.min(maxX, event.clientX - drag.current.dx)),
      y: Math.max(EDGE, Math.min(maxY, event.clientY - drag.current.dy)),
    })
  }
  const onUp = () => {
    drag.current = null
  }

  return (
    <div
      ref={boxRef}
      role="dialog"
      aria-label="Cameras"
      // z-20: above the tab panels. resize-x + overflow-hidden: the browser's own resize corner, width only.
      // Default width: half the screen (two eyes side by side at about 400 px each on a laptop).
      // max-h: never taller than <main>; the tiles scroll then.
      className={`absolute z-20 flex w-[35vw] max-h-[calc(100%-16px)] min-w-[320px] max-w-[calc(100%-16px)] resize-x
        flex-col overflow-hidden text-hud shadow-lg ${HUD_BOX} ${pos ? '' : 'bottom-6 left-5'}`}
      style={{ ...(pos ? { left: pos.x, top: pos.y } : {}), ...(width ? { width } : {}) }}
    >
      {/* Title bar: drag handle, the camera chips, close. touch-none: a finger drags instead of scrolling. */}
      <div
        className="flex cursor-grab touch-none items-center gap-2 border-b border-hud-border px-3 py-2 select-none
          active:cursor-grabbing"
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
      >
        <VideoCamera className="size-4 flex-none text-hud-dim" weight="fill" aria-hidden />
        <div className="flex flex-wrap gap-1.5">
          {CAMERAS.map(({ name, label }) => {
            const on = cameras.shown.includes(name)
            return (
              <button
                key={name}
                onClick={() => cameras.toggle(name)}
                aria-pressed={on}
                className={`cursor-pointer rounded-xs border px-2 py-0.5 text-xs font-medium transition
                  ${on
                    ? 'border-hud-dim bg-white/15 text-hud light:bg-black/10'
                    : 'border-hud-border bg-transparent text-hud-dim hover:text-hud'}`}
              >
                {label}
              </button>
            )
          })}
        </div>
        <button
          onClick={cameras.close}
          aria-label="Close cameras"
          className="ml-auto grid size-6 flex-none cursor-pointer place-items-center rounded-xs border-0 bg-transparent
            text-hud-dim hover:text-hud"
        >
          <X className="size-4" weight="bold" aria-hidden />
        </button>
      </div>

      {/* Tiles: two per row (one alone fills the row); the pictures scale with the window (object-contain keeps their shape). */}
      <div className={`grid min-h-0 flex-1 gap-1.5 overflow-auto p-1.5 ${cameras.shown.length > 1 ? 'grid-cols-2' : 'grid-cols-1'}`}>
        {cameras.shown.map((name) => (
          <CameraTile key={name} name={name} relay={relay} />
        ))}
      </div>
    </div>
  )
}

type TileState = 'connecting' | 'live' | 'failed'

function CameraTile({ name, relay }: { name: CameraName; relay: string }) {
  const camera = CAMERAS.find((c) => c.name === name)!
  const [state, setState] = useState<TileState>('connecting')
  const [attempt, setAttempt] = useState(0) // a new value makes a new request (Retry)
  const imgRef = useRef<HTMLImageElement>(null)
  const src = `${relay}/${name}?n=${attempt}`

  // The src is set here, not in the JSX, for two reasons:
  // - Some browsers keep an MJPEG download running after its <img> is removed, which would keep the
  //   camera busy on the relay. Removing src first ends the download for sure (and, unlike src = '',
  //   doesn't count as a load error).
  // - One tick later: in development React mounts, cleans up and mounts again at once (StrictMode, to
  //   catch effects that don't clean up). The first tick is cancelled, so the relay gets one request.
  useEffect(() => {
    const img = imgRef.current
    if (!img) return
    const timer = setTimeout(() => {
      img.src = src
    })
    return () => {
      clearTimeout(timer)
      img.removeAttribute('src')
    }
  }, [src])

  const retry = () => {
    setState('connecting')
    setAttempt((n) => n + 1)
  }

  return (
    <figure className={`relative m-0 overflow-hidden rounded-xs bg-black/60 ${camera.aspect}`}>
      {state !== 'failed' && (
        <img
          ref={imgRef}
          alt={camera.label}
          onLoad={() => setState('live')}
          onError={(event) => {
            if (event.currentTarget.getAttribute('src')) setState('failed') // not the src removed above
          }}
          className="size-full object-contain"
        />
      )}
      <figcaption className="absolute top-1 left-1 rounded-xs bg-black/55 px-1.5 py-0.5 text-[11px] text-white/80">
        {camera.label}
      </figcaption>
      {state !== 'live' && (
        <div className="absolute inset-0 grid place-content-center justify-items-center gap-2 p-3 text-center text-xs
          text-white/70">
          {state === 'connecting' ? (
            <span>Connecting…</span>
          ) : (
            <>
              {/* An <img> can't see the HTTP status, so all likely causes are listed. */}
              <span>No picture from {relay}/{name}</span>
              <span className="text-white/50">
                Relay not running, or the capture failed (see the relay's log). Opening this camera somewhere
                else also ends this view: the newest viewer wins.
              </span>
              <button
                onClick={retry}
                className="cursor-pointer rounded-xs border border-white/25 bg-transparent px-2 py-0.5 text-xs text-white/85
                  hover:border-white/50"
              >
                Retry
              </button>
            </>
          )}
        </div>
      )}
    </figure>
  )
}
