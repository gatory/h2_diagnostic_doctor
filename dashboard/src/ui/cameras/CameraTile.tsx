// One camera's picture: an <img> loading the relay's MJPEG stream, with its name, and what went wrong
// if no picture comes. `fill`: fill the box it's in (the big camera); otherwise keep the camera's
// shape (a thumbnail).
//
// The <img> exists only while the tile is on screen. Removing it closes the connection, and the relay
// then stops that camera. Neutral colours only: a tile shows pictures, not verdicts.

import { useEffect, useRef, useState } from 'react'
import { CAMERAS, type CameraName } from './cameras'

type TileState = 'connecting' | 'live' | 'failed'

export function CameraTile({ name, relay, fill = false }: { name: CameraName; relay: string; fill?: boolean }) {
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
    <figure className={`relative m-0 overflow-hidden rounded-xs bg-black/60 ${fill ? 'size-full' : camera.aspect}`}>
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
              {fill && (
                <span className="text-white/50">
                  Relay not running, or the camera's capture failed (the relay's log, or its /health, says why).
                </span>
              )}
              <button
                onClick={(event) => {
                  event.stopPropagation() // on a thumbnail: retry, don't also make it the big one
                  retry()
                }}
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
