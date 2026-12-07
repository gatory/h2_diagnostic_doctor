// Where the dashboard connects: which computer runs the bridge, remembered in this browser.
// One hook, called once in App.tsx; its result is passed to whichever panel needs to read or change it.
//
//   const address = useBridgeAddress()          // in App.tsx
//   const client = useBridgeClient(address.url) // a new url makes a new client (reconnects)
//   address.setChoice('local')                  // the bridge runs on this computer
//   address.applyHost('172.16.68.120')        // -> null, or why it was refused
//
// Which address wins: a valid ?bridge= in the page URL (a refused one is reported, never silent), then the choice (Robot on a first visit, since we
// mostly work with live data). Robot = port 8765 on the robot host; This computer = localhost:8765.

import { useState } from 'react'

export const BRIDGE_PORT = 8765 // SERVER_DEFAULTS in bridge/src/h2_bridge/constants.py
export const DEFAULT_ROBOT_HOST = '172.16.68.113' // Thor IP on Lab Wi-Fi
const CHOICE_KEY = 'h2-doctor.bridge.choice'
const HOST_KEY = 'h2-doctor.bridge.robotHost'

export type BridgeChoice = 'robot' | 'local'

export type BridgeAddress = {
  url: string // what the client connects to
  fromQuery: boolean // set by ?bridge= in the page URL: the choice changes nothing until it's removed
  refusedQuery: { value: string; why: string } | null // a ?bridge= that was ignored (the choice is used instead)
  choice: BridgeChoice
  robotHost: string // the IP or name used when choice is 'robot'
  hostSaved: boolean // robotHost was edited (Reset goes back to DEFAULT_ROBOT_HOST)
  setChoice: (choice: BridgeChoice) => void
  /** Remember `host` as the robot's address. Returns null, or why it was refused (nothing changes then). */
  applyHost: (host: string) => string | null
  /** Forget the edited robot host: back to DEFAULT_ROBOT_HOST. */
  resetHost: () => void
}

/** ws://host:8765. */
export function urlFor(host: string): string {
  return `ws://${host}:${BRIDGE_PORT}`
}

/** The url a choice connects to. */
export function choiceUrl(choice: BridgeChoice, robotHost: string): string {
  return urlFor(choice === 'robot' ? robotHost : 'localhost')
}

/** Why `host` can't be the robot's address, or null if it can. Only a bare IP or name: no scheme, port or path. */
export function validateHost(host: string): string | null {
  const text = host.trim()
  if (!text) return `Enter the robot's IP, e.g. ${DEFAULT_ROBOT_HOST}`
  let parsed: URL
  try {
    parsed = new URL(urlFor(text))
  } catch {
    return `Not a valid IP or name, e.g. ${DEFAULT_ROBOT_HOST}`
  }
  // Anything extra (ws://, :port, /path, user@) makes the parsed hostname differ from what was typed.
  if (parsed.hostname !== text.toLowerCase()) return `Only the IP or name, e.g. ${DEFAULT_ROBOT_HOST} (port ${BRIDGE_PORT} is added)`
  return null
}

/** Why `url` can't be a bridge address (for ?bridge=), or null if it can. new WebSocket() throws on anything else. */
export function validateUrl(url: string): string | null {
  let parsed: URL
  try {
    parsed = new URL(url.trim())
  } catch {
    return 'not a valid address'
  }
  if (parsed.protocol !== 'ws:' && parsed.protocol !== 'wss:') return 'must start with ws:// or wss://'
  if (!parsed.hostname) return 'needs a host'
  if (parsed.hash) return 'can’t contain #'
  return null
}

function readSaved(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null // storage blocked: the defaults still work
  }
}

function writeSaved(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    // not remembered; it still applies for this visit
  }
}

function readChoice(): BridgeChoice {
  return readSaved(CHOICE_KEY) === 'local' ? 'local' : 'robot' // nothing (or junk) saved: Robot
}

function readHost(): string | null {
  const saved = readSaved(HOST_KEY)
  return saved !== null && !validateHost(saved) ? saved.trim() : null // a bad saved value never reaches new WebSocket()
}

export function useBridgeAddress(): BridgeAddress {
  const [query] = useState(() => new URLSearchParams(window.location.search).get('bridge'))
  const [choice, setChoiceState] = useState(readChoice)
  const [savedHost, setSavedHost] = useState(readHost)
  const queryWhy = query !== null ? validateUrl(query) : null
  const queryUrl = query !== null && !queryWhy ? query.trim() : null // a bad ?bridge= is ignored, and reported
  const robotHost = savedHost ?? DEFAULT_ROBOT_HOST
  return {
    url: queryUrl ?? choiceUrl(choice, robotHost),
    fromQuery: queryUrl !== null,
    refusedQuery: query !== null && queryWhy ? { value: query, why: queryWhy } : null,
    choice,
    robotHost,
    hostSaved: savedHost !== null,
    setChoice: (next) => {
      writeSaved(CHOICE_KEY, next)
      setChoiceState(next)
    },
    applyHost: (host) => {
      const problem = validateHost(host)
      if (problem) return problem
      writeSaved(HOST_KEY, host.trim())
      setSavedHost(host.trim())
      return null
    },
    resetHost: () => {
      writeSaved(HOST_KEY, null)
      setSavedHost(null)
    },
  }
}
