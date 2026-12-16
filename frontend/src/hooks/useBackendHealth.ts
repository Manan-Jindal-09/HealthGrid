import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../services/apiClient'
import { fetchHealth } from '../services/healthService'
import type { HealthResponse } from '../types/health'

export type HealthState =
  | { phase: 'loading'; data: null; error: null }
  | { phase: 'success'; data: HealthResponse; error: null }
  | { phase: 'error'; data: null; error: ApiError }

interface UseBackendHealthResult {
  state: HealthState
  isRefreshing: boolean
  lastCheckedAt: Date | null
  refresh: () => void
}

/**
 * Loads backend health on mount, re-checks every `pollIntervalMs`, and lets
 * the user refresh manually. Stale requests are aborted so an old response
 * can never overwrite a newer one.
 */
export function useBackendHealth(pollIntervalMs = 30_000): UseBackendHealthResult {
  const [state, setState] = useState<HealthState>({ phase: 'loading', data: null, error: null })
  // Starts true because the first check begins immediately on mount.
  const [isRefreshing, setIsRefreshing] = useState(true)
  const [lastCheckedAt, setLastCheckedAt] = useState<Date | null>(null)
  const controllerRef = useRef<AbortController | null>(null)

  const load = useCallback(async () => {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller

    try {
      const data = await fetchHealth(controller.signal)
      if (!controller.signal.aborted) setState({ phase: 'success', data, error: null })
    } catch (error) {
      if (controller.signal.aborted) return
      setState({ phase: 'error', data: null, error: error as ApiError })
    } finally {
      if (!controller.signal.aborted) {
        setIsRefreshing(false)
        setLastCheckedAt(new Date())
      }
    }
  }, [])

  /** Re-check triggered by the user or the poll timer. */
  const refresh = useCallback(() => {
    setIsRefreshing(true)
    void load()
  }, [load])

  useEffect(() => {
    // Fetching from the API *is* synchronising with an external system; state
    // is only set after the request resolves, so no cascading render occurs.
    // oxlint-disable-next-line react/set-state-in-effect
    void load()
    const timer = window.setInterval(refresh, pollIntervalMs)
    return () => {
      window.clearInterval(timer)
      controllerRef.current?.abort()
    }
  }, [load, refresh, pollIntervalMs])

  return { state, isRefreshing, lastCheckedAt, refresh }
}
