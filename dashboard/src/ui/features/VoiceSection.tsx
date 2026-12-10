// The robot's voice service: speaker volume and light strip colour.
// The volume shown is the robot's own (the bridge asks it every 2 s), not what this page last asked;
// the light strip can't be asked, so it shows the colour last set through the bridge.

import { useEffect, useRef, useState } from 'react'
import type { Controls } from '../../bridge/protocol'
import { BUTTON, Control, QUIET_BUTTON, ReplyLine } from './parts'
import { useCommand, type CommandContext } from './useCommand'

export function VoiceSection({ ctx, controls }: { ctx: CommandContext; controls: Controls }) {
  return (
    <>
      <Volume ctx={ctx} controls={controls} />
      <Light ctx={ctx} controls={controls} />
    </>
  )
}

function Volume({ ctx, controls }: { ctx: CommandContext; controls: Controls }) {
  const command = useCommand(ctx, 'set_volume')
  const [draft, setDraft] = useState<number | null>(null) // while dragging, and until the reply
  const wanted = useRef<number | null>(null) // the newest value to send; a later one replaces it
  const flushing = useRef(false)
  const keyTimer = useRef(0)
  const robot = controls.volume?.value ?? null
  const shown = draft ?? robot ?? 0

  // Send the newest wanted value; if another came in meanwhile, send that one too (never a backlog).
  const flush = async () => {
    if (flushing.current) return
    flushing.current = true
    try {
      while (wanted.current !== null) {
        const volume = wanted.current
        wanted.current = null
        if (volume !== robot) await command.send({ volume })
      }
    } finally {
      flushing.current = false
      setDraft(null) // back to the robot's own value (the bridge asks it right after the command)
    }
  }
  const commit = (value: number | null) => {
    if (value === null) return
    wanted.current = value
    void flush()
  }
  useEffect(() => () => window.clearTimeout(keyTimer.current), [])

  const unknown = robot === null
  return (
    <Control label="Volume">
      <div className="flex items-center gap-4">
        <input
          type="range"
          min={0}
          max={100}
          step={1}
          value={shown}
          disabled={!ctx.ready}
          aria-label="Speaker volume"
          onChange={(event) => setDraft(Number(event.target.value))}
          onPointerUp={(event) => commit(Number(event.currentTarget.value))}
          // Arrow keys: send once they stop for a moment, not once per press.
          onKeyUp={(event) => {
            const value = Number(event.currentTarget.value)
            window.clearTimeout(keyTimer.current)
            keyTimer.current = window.setTimeout(() => commit(value), KEY_SETTLE_MS)
          }}
          className="h-9 flex-1 cursor-pointer accent-primary disabled:cursor-default disabled:opacity-50"
        />
        <span className="w-12 text-right font-mono text-sm text-on-surface tabular-nums">{unknown && draft === null ? '—' : shown}</span>
      </div>
      <ReplyLine reply={command.reply} sending={command.sending} hint={volumeWords(controls)} />
    </Control>
  )
}

const KEY_SETTLE_MS = 500

function volumeWords(controls: Controls): string {
  const v = controls.volume
  if (!v) return 'The robot’s volume isn’t known yet.'
  if (v.code !== 0) return `The robot didn’t answer the volume question (${v.code}).`
  return 'The robot’s own volume. Changes are sent when you let go. The speaker is 10 W: raise it in steps.'
}

const PRESETS: { label: string; rgb: [number, number, number] }[] = [
  { label: 'Off', rgb: [0, 0, 0] },
  { label: 'White', rgb: [255, 255, 255] },
  { label: 'Blue', rgb: [0, 0, 255] },
]

function Light({ ctx, controls }: { ctx: CommandContext; controls: Controls }) {
  const command = useCommand(ctx, 'set_led')
  const [colour, setColour] = useState('#0000ff')
  const disabled = !ctx.ready || command.sending
  const send = (rgb: [number, number, number]) => command.send({ r: rgb[0], g: rgb[1], b: rgb[2] })
  const last = controls.led
  return (
    <Control label="Light strip">
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="color"
          value={colour}
          disabled={disabled}
          aria-label="Light strip colour"
          onChange={(event) => setColour(event.target.value)}
          className="h-9 w-14 cursor-pointer rounded-xs border border-divider bg-tint p-1 disabled:cursor-default disabled:opacity-50"
        />
        <button type="button" disabled={disabled} onClick={() => send(hexToRgb(colour))} className={BUTTON}>
          Set
        </button>
        {PRESETS.map((p) => (
          <button key={p.label} type="button" disabled={disabled} onClick={() => send(p.rgb)} className={QUIET_BUTTON}>
            {p.label}
          </button>
        ))}
      </div>
      <ReplyLine
        reply={command.reply}
        sending={command.sending}
        hint={
          last ? (
            <span className="inline-flex items-center gap-2">
              Last set through the bridge:
              <span className="inline-block size-3 rounded-full border border-divider" style={{ background: `rgb(${last.join(',')})` }} />
              <span className="font-mono">{last.join(', ')}</span>
            </span>
          ) : (
            'The robot can’t be asked its colour; this shows the last one set from here.'
          )
        }
      />
    </Control>
  )
}

function hexToRgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}
