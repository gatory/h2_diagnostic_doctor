// The Cameras pane: one camera big, the others that are on as thumbnails below it. Click a thumbnail
// to make it the big one; the chips turn cameras on and off.
//
// Nothing streams while the pane isn't on screen (`open` false): no <img>, so the relay runs no camera.

import type { Cameras } from './cameras'
import { CAMERAS } from './cameras'
import { CameraTile } from './CameraTile'

type Props = { open: boolean; cameras: Cameras; relay: string }

export function CameraDeck({ open, cameras, relay }: Props) {
  if (!open) return null
  const thumbnails = cameras.on.filter((name) => name !== cameras.main)

  return (
    <div className="flex h-full flex-col gap-2 bg-panel p-2">
      <div className="flex flex-none flex-wrap gap-1.5">
        {CAMERAS.map(({ name, label }) => {
          const on = cameras.on.includes(name)
          return (
            <button
              key={name}
              onClick={() => cameras.toggle(name)}
              aria-pressed={on}
              className={`cursor-pointer rounded-xs border px-2 py-0.5 text-xs font-medium transition
                ${on
                  ? 'border-placeholder bg-on-surface/15 text-on-surface'
                  : 'border-divider bg-transparent text-placeholder hover:text-on-surface'}`}
            >
              {label}
            </button>
          )
        })}
      </div>

      {cameras.main ? (
        <div className="min-h-0 flex-1">
          {/* key: a new camera gets a new tile (and a new connection), not the old one's state */}
          <CameraTile key={cameras.main} name={cameras.main} relay={relay} fill />
        </div>
      ) : (
        <p className="m-0 grid flex-1 place-items-center text-sm text-placeholder">
          No camera on. Pick one above, or tap L1 / R1 / L2 / R2 on the controller.
        </p>
      )}

      {thumbnails.length > 0 && (
        <div className="grid flex-none grid-cols-4 gap-2">
          {thumbnails.map((name) => (
            // A div acting as a button: a <button> can't hold the tile's own Retry button.
            <div
              key={name}
              role="button"
              tabIndex={0}
              onClick={() => cameras.show(name)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  cameras.show(name)
                }
              }}
              aria-label={`Show ${CAMERAS.find((c) => c.name === name)!.label} big`}
              className="cursor-pointer rounded-xs hover:opacity-85"
            >
              <CameraTile name={name} relay={relay} />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
