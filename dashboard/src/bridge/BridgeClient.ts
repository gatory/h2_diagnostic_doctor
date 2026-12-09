// The connection to the bridge's WebSocket server: keeps only the newest snapshot, and
// reconnects on its own (the server may start after the page, or restart).
//
//   const client = new BridgeClient('ws://172.16.68.113:8765')  // the url comes from useBridgeAddress()
//   const stop = client.subscribe(() => draw(client.latest))   // after every message / state change
//   const reply = await client.send('set_volume', { volume: 40 }, key)  // a command; only we get the reply
//   client.close()

import { PROTOCOL, type CommandArgs, type CommandName, type ReplyMessage, type SnapshotMessage } from './protocol'

export type ConnectionState = 'connecting' | 'open' | 'closed'

const RETRY_MS = 2000
const RATE_WINDOW_MS = 2000 // receivedHz() averages over this
const REPLY_TIMEOUT_MS = 15000 // a command's reply: the bridge's own RPC timeout is 2 s, plus a queue

export class BridgeClient {
  readonly url: string
  state: ConnectionState = 'connecting'
  /** The newest snapshot; kept after a disconnect (the last thing the bridge said). */
  latest: SnapshotMessage | null = null
  /** The protocol number in the bridge's newest snapshot message, also one that was ignored for it; null before any. */
  bridgeProtocol: number | null = null

  private socket: WebSocket | null = null
  private listeners = new Set<() => void>()
  private retryTimer = 0
  private closed = false
  private warnedProtocol = false
  private arrivals: number[] = [] // performance.now() of each message in the last RATE_WINDOW_MS
  private pending = new Map<string, (reply: ReplyMessage) => void>() // command id -> its promise's resolve
  private nextId = 1

  constructor(url: string) {
    this.url = url
    this.connect()
  }

  /** Call `listener` after every message and connection change. Returns the unsubscribe function. */
  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /** Snapshots received per second, over the last 2 s (0 when nothing is arriving). */
  receivedHz(): number {
    this.dropOldArrivals(performance.now())
    return this.arrivals.length / (RATE_WINDOW_MS / 1000)
  }

  private dropOldArrivals(now: number) {
    const cutoff = now - RATE_WINDOW_MS
    let i = 0
    while (i < this.arrivals.length && this.arrivals[i] < cutoff) i++
    if (i) this.arrivals.splice(0, i)
  }

  /** Send a command to the bridge. Always resolves (never rejects): with the bridge's reply, or with a
   *  'refused' reply made here when it couldn't be sent or no reply came. */
  send<N extends CommandName>(name: N, args: CommandArgs[N], key: string): Promise<ReplyMessage> {
    const id = `c${this.nextId++}`
    const local = (error: string): ReplyMessage =>
      ({ type: 'reply', protocol: PROTOCOL, id, name, status: 'refused', error, code: null, seconds: null })
    const socket = this.socket
    if (!socket || socket.readyState !== WebSocket.OPEN) return Promise.resolve(local('not connected to the bridge'))
    return new Promise((resolve) => {
      const timer = window.setTimeout(() => {
        this.pending.delete(id)
        resolve(local('no reply from the bridge'))
      }, REPLY_TIMEOUT_MS)
      this.pending.set(id, (reply) => {
        window.clearTimeout(timer)
        resolve(reply)
      })
      socket.send(JSON.stringify({ type: 'command', id, key, name, args }))
    })
  }

  /** Answer every command still waiting (the connection went away: their replies won't come). */
  private dropPending(error: string) {
    for (const [id, resolve] of this.pending) {
      resolve({ type: 'reply', protocol: PROTOCOL, id, name: '', status: 'refused', error, code: null, seconds: null })
    }
    this.pending.clear()
  }

  /** Disconnect for good (no more retries). Safe to call twice. */
  close() {
    this.closed = true
    this.dropPending('disconnected')
    window.clearTimeout(this.retryTimer)
    this.socket?.close()
    this.socket = null
  }

  private connect() {
    if (this.closed) return
    this.setState('connecting')
    const socket = new WebSocket(this.url)
    this.socket = socket
    socket.onopen = () => this.setState('open')
    socket.onmessage = (event) => this.receive(event.data)
    socket.onclose = () => {
      if (this.socket !== socket) return // replaced or closed on purpose
      this.socket = null
      this.dropPending('the connection to the bridge was lost; check whether it was done')
      this.setState('closed')
      this.retryTimer = window.setTimeout(() => this.connect(), RETRY_MS)
    }
    // onerror is always followed by onclose, which does the retry.
  }

  private receive(data: unknown) {
    if (typeof data !== 'string') return
    let message: SnapshotMessage | ReplyMessage
    try {
      message = JSON.parse(data)
    } catch {
      return // not JSON: ignore it rather than drop the connection
    }
    if (message?.type === 'reply') {
      const resolve = message.id !== null ? this.pending.get(message.id) : undefined
      if (resolve && message.id !== null) {
        this.pending.delete(message.id)
        resolve(message)
      }
      return
    }
    if (message?.type !== 'snapshot') return
    this.bridgeProtocol = message.protocol
    if (message.protocol !== PROTOCOL) {
      if (!this.warnedProtocol) {
        console.warn(`bridge speaks protocol ${message.protocol}, dashboard ${PROTOCOL}`)
        this.notify() // once, so Settings can say why nothing arrives
      }
      this.warnedProtocol = true
      return
    }
    this.latest = message
    const now = performance.now()
    this.arrivals.push(now)
    this.dropOldArrivals(now)
    this.notify()
  }

  private setState(state: ConnectionState) {
    this.state = state
    this.notify()
  }

  private notify() {
    for (const listener of this.listeners) listener()
  }
}
