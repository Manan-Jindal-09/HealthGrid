import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { useAuth } from '../hooks/useAuth'
import { createRealtimeClient } from '../services/realtime/client'
import type { ConnectionState } from '../services/realtime/realtime.types'
import { setFreshnessThresholds } from '../utils/freshness'
import { RealtimeContext, type RealtimeContextValue } from './realtime-context'

/**
 * Owns the single WebSocket of this tab. Connects once the user is signed in,
 * disconnects on sign-out (or when another user signs in). Pages never open
 * sockets themselves: they subscribe through hooks/useRealtime.ts.
 */
export function RealtimeProvider({ children }: { children: ReactNode }) {
  const { status, user } = useAuth()
  const [client] = useState(createRealtimeClient)
  const [state, setState] = useState<ConnectionState>(client.state)
  const userId = status === 'authenticated' ? (user?.id ?? null) : null

  useEffect(
    () =>
      client.onState((next) => {
        if (next === 'connected') setFreshnessThresholds(client.thresholds)
        setState(next)
      }),
    [client],
  )

  useEffect(() => {
    if (!userId) return
    client.start()
    return () => client.stop()
  }, [client, userId])

  const value = useMemo<RealtimeContextValue>(
    () => ({
      client: userId ? client : null,
      state: userId ? state : 'idle',
      lastConnectedAt: client.lastConnectedAt,
      lastError: client.lastError,
      thresholds: client.thresholds,
      retry: () => client.retry(),
    }),
    [client, state, userId],
  )

  return <RealtimeContext.Provider value={value}>{children}</RealtimeContext.Provider>
}
