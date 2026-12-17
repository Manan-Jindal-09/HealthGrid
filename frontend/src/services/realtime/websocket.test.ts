import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FakeSocket } from '../../test/realtime'
import type { EventEnvelope } from './realtime.types'
import { RealtimeClient, websocketUrl } from './websocket'

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

function makeClient(getTicket: () => Promise<string> = async () => 'tkt', options: Partial<ConstructorParameters<typeof RealtimeClient>[0]> = {}) {
  return new RealtimeClient({
    getTicket,
    url: () => 'ws://host/api/ws',
    WebSocketImpl: FakeSocket as unknown as typeof WebSocket,
    baseDelayMs: 1000,
    maxDelayMs: 8000,
    random: () => 1,
    ...options,
  })
}

function latest(): FakeSocket {
  return FakeSocket.instances.at(-1) as FakeSocket
}

describe('RealtimeClient', () => {
  beforeEach(() => {
    FakeSocket.instances = []
    FakeSocket.autoReady = false
  })
  afterEach(() => {
    vi.useRealTimers()
    FakeSocket.autoReady = true
  })

  it('connects with a ticket in the URL (never a token) and becomes connected on ready', async () => {
    const client = makeClient()
    const states: string[] = []
    client.onState((state) => states.push(state))
    client.start()
    await flush()
    expect(latest().url).toBe('ws://host/api/ws?ticket=tkt')
    expect(client.state).toBe('connecting')
    latest().ready()
    expect(client.state).toBe('connected')
    expect(states).toEqual(['connecting', 'connected'])
    expect(client.thresholds).toEqual({ fresh_max_minutes: 30, aging_max_minutes: 120 })
    client.stop()
  })

  it('sends a subscription once per channel and restores it after a reconnect', async () => {
    vi.useFakeTimers()
    const client = makeClient()
    client.start()
    await vi.advanceTimersByTimeAsync(0)
    latest().ready()
    const releaseA = client.subscribe('request:1')
    const releaseB = client.subscribe('request:1') // second component, same channel
    expect(latest().subscriptions()).toEqual(['request:1'])

    const resync = vi.fn()
    client.onResync(resync)
    latest().drop(1006)
    expect(client.state).toBe('reconnecting')
    await vi.advanceTimersByTimeAsync(1000)
    const second = latest()
    second.ready()
    expect(second.subscriptions()).toEqual(['request:1'])
    expect(resync).toHaveBeenCalledTimes(1) // pages re-read REST state

    releaseA()
    expect(second.sent.some((m) => m.type === 'unsubscribe')).toBe(false)
    releaseB()
    expect(second.sent.at(-1)).toEqual({ type: 'unsubscribe', channel: 'request:1' })
    client.stop()
  })

  it('backs off exponentially with jitter and gives up after max attempts', async () => {
    vi.useFakeTimers()
    const client = makeClient(async () => 'tkt', { maxAttempts: 3, random: () => 0 })
    client.start()
    await vi.advanceTimersByTimeAsync(0)
    const delays: number[] = []
    for (let attempt = 0; attempt < 3; attempt += 1) {
      const before = FakeSocket.instances.length
      latest().drop(1006)
      let waited = 0
      while (FakeSocket.instances.length === before) {
        await vi.advanceTimersByTimeAsync(50)
        waited += 50
      }
      delays.push(waited)
    }
    // random() = 0 -> half the exponential delay: 500, 1000, 2000 ms
    expect(delays).toEqual([500, 1000, 2000])
    latest().drop(1006)
    expect(client.state).toBe('error')
    client.retry()
    await vi.advanceTimersByTimeAsync(0)
    latest().ready()
    expect(client.state).toBe('connected')
    client.stop()
  })

  it('deduplicates events by id and ignores malformed messages', async () => {
    const client = makeClient()
    const received: EventEnvelope[] = []
    client.onEvent((event) => received.push(event))
    client.start()
    await flush()
    latest().ready()
    latest().emit('resource.updated', { n: 1 }, 'same-id')
    latest().emit('resource.updated', { n: 1 }, 'same-id')
    latest().onmessage?.({ data: 'not json' })
    latest().onmessage?.({ data: JSON.stringify({ hello: 'world' }) })
    expect(received.map((event) => event.event_id)).toEqual(['same-id'])
    client.stop()
  })

  it('stops for good when the session is gone (ticket 401)', async () => {
    const expired = Object.assign(new Error('expired'), { status: 401 })
    const client = makeClient(() => Promise.reject(expired))
    client.start()
    await flush()
    expect(client.state).toBe('error')
    expect(FakeSocket.instances).toHaveLength(0)
  })

  it('does not fight another tab when replaced (4409) and closes on stop', async () => {
    const client = makeClient()
    client.start()
    await flush()
    latest().ready()
    latest().drop(4409)
    expect(client.state).toBe('disconnected')
    expect(client.lastError).toMatch(/too many tabs/)

    client.retry()
    await flush()
    const socket = latest()
    socket.ready()
    client.stop()
    expect(socket.closedWith).toBe(1000)
    expect(client.state).toBe('idle')
  })

  it('goes offline and reconnects when the browser is back online', async () => {
    const client = makeClient()
    client.start()
    await flush()
    latest().ready()
    window.dispatchEvent(new Event('offline'))
    expect(client.state).toBe('disconnected')
    window.dispatchEvent(new Event('online'))
    await flush()
    latest().ready()
    expect(client.state).toBe('connected')
    client.stop()
  })

  it('closes a silent connection after missed heartbeats', async () => {
    vi.useFakeTimers()
    const client = makeClient()
    client.start()
    await vi.advanceTimersByTimeAsync(0)
    latest().ready()
    const first = latest()
    await vi.advanceTimersByTimeAsync(25000)
    expect(first.sent).toContainEqual({ type: 'ping' })
    await vi.advanceTimersByTimeAsync(50000) // no pong for > 2.5 heartbeats
    expect(first.closedWith).toBe(4000)
    expect(client.state).toBe('reconnecting')
    client.stop()
  })

  it('derives the WebSocket URL from the API base', () => {
    const location = { protocol: 'https:', host: 'app.example' } as Location
    expect(websocketUrl('/api', location)).toBe('wss://app.example/api/ws')
    expect(websocketUrl('http://127.0.0.1:8000/api/', location)).toBe('ws://127.0.0.1:8000/api/ws')
  })
})
