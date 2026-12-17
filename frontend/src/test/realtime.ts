import { act } from '@testing-library/react'
import type { EventType } from '../services/realtime/realtime.types'
import { RealtimeClient } from '../services/realtime/websocket'

/**
 * Test double for the browser WebSocket. The real RealtimeClient runs on top of
 * it, so page tests exercise the real subscription, dedupe and resync logic.
 */
export class FakeSocket {
  static instances: FakeSocket[] = []
  /** When true (default) new sockets answer `connection.ready` by themselves. */
  static autoReady = true

  readyState = 0
  sent: Record<string, unknown>[] = []
  closedWith: number | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null
  onerror: (() => void) | null = null
  readonly url: string

  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
    if (FakeSocket.autoReady) queueMicrotask(() => this.ready())
  }

  send(data: string): void {
    this.sent.push(JSON.parse(data) as Record<string, unknown>)
  }

  close(code = 1000): void {
    this.closedWith = code
    this.readyState = 3
  }

  // ----- helpers for tests -----

  ready(): void {
    if (this.readyState === 3) return
    this.readyState = 1
    this.emit('connection.ready', {
      connection_id: 'c1',
      role: 'patient',
      channels: [],
      heartbeat_seconds: 25,
      freshness: { fresh_max_minutes: 30, aging_max_minutes: 120 },
      redis_connected: true,
    })
  }

  emit(type: EventType, data: Record<string, unknown> = {}, eventId: string = crypto.randomUUID()): void {
    this.onmessage?.({
      data: JSON.stringify({
        event_id: eventId,
        event_type: type,
        event_version: 1,
        timestamp: new Date().toISOString(),
        data,
      }),
    })
  }

  drop(code = 1006): void {
    this.readyState = 3
    this.onclose?.({ code })
  }

  subscriptions(): string[] {
    return this.sent.filter((m) => m.type === 'subscribe').map((m) => String(m.channel))
  }
}

export const realtime = {
  client: null as RealtimeClient | null,
  latest(): FakeSocket {
    const socket = FakeSocket.instances.at(-1)
    if (!socket) throw new Error('No WebSocket was opened')
    return socket
  },
  /** Send an event through the newest socket, inside act(). */
  emit(type: EventType, data: Record<string, unknown> = {}, eventId?: string): void {
    act(() => realtime.latest().emit(type, data, eventId))
  },
  reset(): void {
    FakeSocket.instances = []
    FakeSocket.autoReady = true
    realtime.client = null
  },
}

export function createFakeRealtimeClient(): RealtimeClient {
  const client = new RealtimeClient({
    getTicket: async () => 'test-ticket',
    url: () => 'ws://localhost/api/ws',
    WebSocketImpl: FakeSocket as unknown as typeof WebSocket,
    baseDelayMs: 5,
    maxDelayMs: 20,
    random: () => 1,
  })
  realtime.client = client
  return client
}
