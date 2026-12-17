import { useContext, useEffect, useRef } from 'react'
import { RealtimeContext, type RealtimeContextValue } from '../context/realtime-context'
import type { EventEnvelope, EventType } from '../services/realtime/realtime.types'

const OFFLINE: RealtimeContextValue = {
  client: null,
  state: 'idle',
  lastConnectedAt: null,
  lastError: null,
  thresholds: { fresh_max_minutes: 30, aging_max_minutes: 120 },
  retry: () => undefined,
}

/** Connection state and actions. Outside <RealtimeProvider> it reports "idle". */
export function useRealtime(): RealtimeContextValue {
  return useContext(RealtimeContext) ?? OFFLINE
}

/** True while live updates are flowing (pages fall back to polling otherwise). */
export function useIsLive(): boolean {
  return useRealtime().state === 'connected'
}

/**
 * Join a logical channel while the component is mounted (null = none).
 * Reference-counted in the client: two components may share one channel, and
 * subscriptions are restored automatically after a reconnect.
 */
export function useRealtimeChannel(channel: string | null | undefined): void {
  const { client } = useRealtime()
  useEffect(() => {
    if (!client || !channel) return
    return client.subscribe(channel)
  }, [client, channel])
}

/** Call ``handler`` for events of the given types (latest handler, no re-subscribe). */
export function useRealtimeEvents(types: EventType[], handler: (event: EventEnvelope) => void): void {
  const { client } = useRealtime()
  const handlerRef = useRef(handler)
  const typesKey = types.join(',')
  useEffect(() => {
    handlerRef.current = handler
  })
  useEffect(() => {
    if (!client) return
    const wanted = new Set(typesKey.split(','))
    return client.onEvent((event) => {
      if (wanted.has(event.event_type)) handlerRef.current(event)
    })
  }, [client, typesKey])
}

export interface LiveReloadOptions {
  types: EventType[]
  /** Extra channel to join (default channels such as the user's own are automatic). */
  channel?: string | null
  /** Only reload for events that concern this page. */
  match?: (event: EventEnvelope) => boolean
  debounceMs?: number
}

/**
 * Re-read data from the REST API (the source of truth) when a relevant event
 * arrives, and after every reconnect, because events sent while this tab was
 * offline are not replayed. Bursts of events cause one reload.
 */
export function useLiveReload(reload: () => void, options: LiveReloadOptions): void {
  const { client } = useRealtime()
  useRealtimeChannel(options.channel)
  const reloadRef = useRef(reload)
  const optionsRef = useRef(options)
  useEffect(() => {
    reloadRef.current = reload
    optionsRef.current = options
  })
  useEffect(() => {
    if (!client) return
    let timer: ReturnType<typeof setTimeout> | undefined
    const trigger = () => {
      clearTimeout(timer)
      timer = setTimeout(() => reloadRef.current(), optionsRef.current.debounceMs ?? 250)
    }
    const offEvent = client.onEvent((event) => {
      const { types, match } = optionsRef.current
      if (types.includes(event.event_type) && (!match || match(event))) trigger()
    })
    const offResync = client.onResync(trigger)
    return () => {
      offEvent()
      offResync()
      clearTimeout(timer)
    }
  }, [client])
}

/** Join several channels (e.g. one per visible hospital). Order does not matter. */
export function useRealtimeChannels(channelList: string[]): void {
  const { client } = useRealtime()
  const key = [...new Set(channelList)].sort().join('|')
  useEffect(() => {
    if (!client || !key) return
    const releases = key.split('|').map((channel) => client.subscribe(channel))
    return () => releases.forEach((release) => release())
  }, [client, key])
}
