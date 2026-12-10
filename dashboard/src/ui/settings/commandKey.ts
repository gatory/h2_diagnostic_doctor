// The command key: the secret the bridge wants with every command (H2_COMMAND_KEY in the bridge's
// bridge/.env). Typed once in Settings, remembered in this browser only (localStorage), never in the
// page's code or URL. One hook, called once in App.tsx: Settings edits it, the Features tab sends it.
//
//   const commandKey = useCommandKey()
//   commandKey.save('the-key')   // or .clear()
//   client.send('set_volume', { volume: 40 }, commandKey.key!)

import { useState } from 'react'

const KEY_STORAGE = 'h2-doctor.commandKey'

export type CommandKey = {
  key: string | null // null: none saved, so the Features tab's controls stay off
  save: (key: string) => void
  clear: () => void
}

function read(): string | null {
  try {
    return localStorage.getItem(KEY_STORAGE) || null
  } catch {
    return null
  }
}

function write(key: string | null) {
  try {
    if (key === null) localStorage.removeItem(KEY_STORAGE)
    else localStorage.setItem(KEY_STORAGE, key)
  } catch {
    // storage blocked: the key still works until the page is reloaded
  }
}

export function useCommandKey(): CommandKey {
  const [key, setKey] = useState(read)
  return {
    key,
    save: (next) => {
      const trimmed = next.trim()
      write(trimmed || null)
      setKey(trimmed || null)
    },
    clear: () => {
      write(null)
      setKey(null)
    },
  }
}
