import {
  DEFAULT_FRESHNESS,
  type ConnectionState,
  type EventEnvelope,
  type FreshnessThresholds,
  type ReadyEventData,
} from './realtime.types'

/**
 * One WebSocket per signed-in browser tab, shared by every page (see
 * realtime-context.tsx). Framework-free so it can be unit tested.
 *
 * Lifecycle
 *  1. Ask the backend for a single-use ticket (POST /api/realtime/ticket, Bearer).
 *  2. Open /api/ws?ticket=... (tokens never go into the URL; the ticket is useless
 *     after one use or 30 seconds).
 *  3. On `connection.ready`: re-send this tab's subscriptions, start the heartbeat.
 *     After a reconnect, emit `resync` so pages re-read the REST API: Redis
 *     Pub/Sub does not keep events for clients that were away.
 *  4. On a drop: retry with exponential backoff and jitter; give up after
 *     `maxAttempts` (state `error`, manual retry); stop on logout.
 */

export type EventListener = (event: EventEnvelope) => void
export type StateListener = (state: ConnectionState) => void

export interface TicketError extends Error {
  status?: number
}

export interface RealtimeClientOptions {
  getTicket: () => Promise<string>
  url: () => string
  WebSocketImpl?: typeof WebSocket
  maxAttempts?: number
  baseDelayMs?: number
  maxDelayMs?: number
  random?: () => number
}

const NO_RETRY_CODES = new Set([4403, 4409])
const SEEN_LIMIT = 500

export class RealtimeClient {
  state: ConnectionState = 'idle'
  thresholds: FreshnessThresholds = DEFAULT_FRESHNESS
  lastConnectedAt: Date | null = null
  lastError: string | null = null

  private readonly options: Required<RealtimeClientOptions>
  private socket: WebSocket | null = null
  private running = false
  private generation = 0
  private attempts = 0
  private everConnected = false
  private reconnectTimer: ReturnType<typeof setTimeout> | undefined
  private heartbeatTimer: ReturnType<typeof setInterval> | undefined
  private lastMessageAt = 0
  private heartbeatMs = 25000
  private readonly refCounts = new Map<string, number>()
  private readonly seen = new Set<string>()
  private readonly seenOrder: string[] = []
  private readonly listeners = new Set<EventListener>()
  private readonly stateListeners = new Set<StateListener>()
  private readonly resyncListeners = new Set<() => void>()

  constructor(options: RealtimeClientOptions) {
    this.options = {
      WebSocketImpl: globalThis.WebSocket,
      maxAttempts: 8,
      baseDelayMs: 1000,
      maxDelayMs: 30000,
      random: Math.random,
      ...options,
    }
  }

  // ----- public API -----

  start(): void {
    if (this.running) return
    this.running = true
    this.attempts = 0
    window.addEventListener('online', this.handleOnline)
    window.addEventListener('offline', this.handleOffline)
    void this.open()
  }

  /** Close for good (logout). Pending timers and the socket are cleaned up. */
  stop(): void {
    this.running = false
    this.generation += 1
    window.removeEventListener('online', this.handleOnline)
    window.removeEventListener('offline', this.handleOffline)
    this.clearTimers()
    this.closeSocket(1000, 'signed out')
    this.everConnected = false
    this.setState('idle')
  }

  /** Manual "Reconnect" after the client gave up. */
  retry(): void {
    if (!this.running) return
    this.attempts = 0
    this.clearTimers()
    this.closeSocket(1000, 'retry')
    void this.open()
  }

  subscribe(channel: string): () => void {
    const count = this.refCounts.get(channel) ?? 0
    this.refCounts.set(channel, count + 1)
    if (count === 0) this.send({ type: 'subscribe', channel })
    let released = false
    return () => {
      if (released) return
      released = true
      const current = this.refCounts.get(channel) ?? 0
      if (current <= 1) {
        this.refCounts.delete(channel)
        this.send({ type: 'unsubscribe', channel })
      } else {
        this.refCounts.set(channel, current - 1)
      }
    }
  }

  onEvent(listener: EventListener): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  onState(listener: StateListener): () => void {
    this.stateListeners.add(listener)
    return () => this.stateListeners.delete(listener)
  }

  /** Called after every reconnect: re-read state from the REST API. */
  onResync(listener: () => void): () => void {
    this.resyncListeners.add(listener)
    return () => this.resyncListeners.delete(listener)
  }

  // ----- internals -----

  private setState(state: ConnectionState): void {
    if (this.state === state) return
    this.state = state
    for (const listener of this.stateListeners) listener(state)
  }

  private async open(): Promise<void> {
    const generation = ++this.generation
    this.setState(this.everConnected ? 'reconnecting' : 'connecting')
    let ticket: string
    try {
      ticket = await this.options.getTicket()
    } catch (caught) {
      if (generation !== this.generation || !this.running) return
      const status = (caught as TicketError).status
      if (status === 401 || status === 403) {
        // The session itself is gone: AuthContext signs the user out.
        this.lastError = 'Your session has ended.'
        this.setState('error')
        return
      }
      this.scheduleReconnect()
      return
    }
    if (generation !== this.generation || !this.running) return

    const separator = this.options.url().includes('?') ? '&' : '?'
    const socket = new this.options.WebSocketImpl(
      `${this.options.url()}${separator}ticket=${encodeURIComponent(ticket)}`,
    )
    this.socket = socket
    socket.onmessage = (message) => {
      if (generation === this.generation) this.handleMessage(message.data)
    }
    socket.onclose = (event) => {
      if (generation === this.generation) this.handleClose(event.code)
    }
    socket.onerror = () => {
      /* onclose follows and decides what to do */
    }
  }

  private handleMessage(raw: unknown): void {
    this.lastMessageAt = Date.now()
    let event: EventEnvelope
    try {
      if (typeof raw !== 'string') return
      event = JSON.parse(raw) as EventEnvelope
      if (typeof event?.event_id !== 'string' || typeof event.event_type !== 'string') return
    } catch {
      return // malformed message: ignore, never crash the page
    }
    if (this.seen.has(event.event_id)) return
    this.seen.add(event.event_id)
    this.seenOrder.push(event.event_id)
    if (this.seenOrder.length > SEEN_LIMIT) this.seen.delete(this.seenOrder.shift() as string)

    if (event.event_type === 'connection.ready') {
      const data = event.data as unknown as ReadyEventData
      this.thresholds = data.freshness ?? DEFAULT_FRESHNESS
      this.heartbeatMs = Math.max(5, data.heartbeat_seconds ?? 25) * 1000
      const reconnected = this.everConnected
      this.everConnected = true
      this.attempts = 0
      this.lastError = null
      this.lastConnectedAt = new Date()
      this.setState('connected') // first: send() only writes to a connected socket
      for (const channel of this.refCounts.keys()) this.send({ type: 'subscribe', channel })
      this.startHeartbeat()
      if (reconnected) for (const listener of this.resyncListeners) listener()
      return
    }
    if (event.event_type === 'connection.error') {
      const data = event.data as { message?: string }
      this.lastError = data.message ?? 'Real-time connection error.'
    }
    for (const listener of this.listeners) {
      try {
        listener(event)
      } catch {
        // One broken page handler must not stop delivery to the others.
      }
    }
  }

  private handleClose(code: number): void {
    this.socket = null
    this.stopHeartbeat()
    if (!this.running) return
    if (NO_RETRY_CODES.has(code)) {
      this.lastError =
        code === 4409 ? 'Opened in too many tabs. Close one and reconnect.' : 'Connection refused.'
      this.setState(code === 4409 ? 'disconnected' : 'error')
      return
    }
    this.scheduleReconnect()
  }

  private scheduleReconnect(): void {
    this.attempts += 1
    if (this.attempts > this.options.maxAttempts) {
      this.lastError = 'Could not reach the live update service.'
      this.setState('error')
      return
    }
    this.setState(this.everConnected ? 'reconnecting' : 'connecting')
    const exponential = Math.min(this.options.maxDelayMs, this.options.baseDelayMs * 2 ** (this.attempts - 1))
    const delay = exponential * (0.5 + this.options.random() * 0.5) // jitter: spread reconnects
    clearTimeout(this.reconnectTimer)
    this.reconnectTimer = setTimeout(() => void this.open(), delay)
  }

  private startHeartbeat(): void {
    this.stopHeartbeat()
    this.heartbeatTimer = setInterval(() => {
      if (Date.now() - this.lastMessageAt > this.heartbeatMs * 2.5) {
        // No pong for too long: the connection is dead even if the browser did not notice.
        this.closeSocket(4000, 'heartbeat timeout')
        this.handleClose(4000)
        return
      }
      this.send({ type: 'ping' })
    }, this.heartbeatMs)
  }

  private stopHeartbeat(): void {
    clearInterval(this.heartbeatTimer)
    this.heartbeatTimer = undefined
  }

  private clearTimers(): void {
    clearTimeout(this.reconnectTimer)
    this.reconnectTimer = undefined
    this.stopHeartbeat()
  }

  private closeSocket(code: number, reason: string): void {
    const socket = this.socket
    this.socket = null
    this.generation += 1 // ignore late events from the old socket
    if (socket && socket.readyState <= 1) {
      try {
        socket.close(code, reason)
      } catch {
        /* already closing */
      }
    }
  }

  private send(message: Record<string, unknown>): void {
    // Before `connection.ready` nothing is sent: subscriptions are re-sent on ready.
    if (this.socket && this.socket.readyState === 1 && this.state === 'connected') {
      this.socket.send(JSON.stringify(message))
    }
  }

  private readonly handleOnline = () => {
    if (this.running && this.state !== 'connected') this.retry()
  }

  private readonly handleOffline = () => {
    if (!this.running) return
    this.clearTimers()
    this.closeSocket(1000, 'offline')
    this.setState('disconnected')
  }
}

/** ws(s)://host/api/ws, derived from the API base URL (relative in development). */
export function websocketUrl(apiBase: string, location: Location = window.location): string {
  const base = apiBase.replace(/\/$/, '')
  if (/^https?:\/\//.test(base)) return `${base.replace(/^http/, 'ws')}/ws`
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${location.host}${base}/ws`
}
