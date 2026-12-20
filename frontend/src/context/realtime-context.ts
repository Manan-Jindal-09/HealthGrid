import { createContext } from 'react'
import type { ConnectionState, FreshnessThresholds } from '../services/realtime/realtime.types'
import type { RealtimeClient } from '../services/realtime/websocket'

export interface RealtimeContextValue {
  /** null while signed out. */
  client: RealtimeClient | null
  state: ConnectionState
  lastConnectedAt: Date | null
  lastError: string | null
  thresholds: FreshnessThresholds
  retry: () => void
}

/** Provided by <RealtimeProvider> (RealtimeContext.tsx), read with the hooks in hooks/useRealtime.ts. */
export const RealtimeContext = createContext<RealtimeContextValue | null>(null)
