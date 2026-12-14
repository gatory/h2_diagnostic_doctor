// The command key field: what the Features tab sends with every command. Hidden as dots; Save
// (or Enter) remembers it in this browser, Forget removes it. Whether it's right only shows when a
// command is sent (the bridge says "wrong command key").

import { useState } from 'react'
import type { Controls } from '../../bridge/protocol'
import type { CommandKey } from './commandKey'
import { Row } from './controls'

const FIELD = 'h-9 min-w-0 rounded-xs border border-divider bg-tint px-3 font-mono text-sm outline-none focus:border-primary'

export function CommandKeyField({ commandKey, controls }: { commandKey: CommandKey; controls: Controls | null | undefined }) {
  const [text, setText] = useState('')

  return (
    <div className="grid gap-3">
      <Row label="Command key">
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            commandKey.save(text)
            setText('')
          }}
        >
          <input
            type="password"
            value={text}
            onChange={(event) => setText(event.target.value)}
            aria-label="Command key"
            autoComplete="off"
            placeholder={commandKey.key ? '•••••••• (saved)' : 'H2_COMMAND_KEY from the bridge'}
            className={`${FIELD} flex-1 text-on-surface`}
          />
          <button
            type="submit"
            disabled={!text.trim()}
            className="cursor-pointer rounded-xs border-0 bg-primary px-5 text-sm font-medium text-white
              disabled:cursor-default disabled:opacity-40"
          >
            Save
          </button>
          <button
            type="button"
            onClick={commandKey.clear}
            disabled={!commandKey.key}
            className="cursor-pointer rounded-xs border-0 bg-tint px-4 text-sm text-on-surface
              disabled:cursor-default disabled:opacity-40"
          >
            Forget
          </button>
        </form>
      </Row>
      <p className="m-0 text-sm text-placeholder">
        {commandKey.key ? 'Saved in this browser only. ' : 'Needed for the Features tab’s controls. '}
        {bridgeWords(controls)}
      </p>
    </div>
  )
}

/** What the bridge says about commands, in words. */
function bridgeWords(controls: Controls | null | undefined): string {
  if (controls === undefined || controls === null) return 'This bridge doesn’t take commands.'
  if (controls.enabled) return 'The bridge takes commands from browsers with the key.'
  return `The bridge takes no commands right now: ${controls.off_reason ?? 'off'}.`
}
