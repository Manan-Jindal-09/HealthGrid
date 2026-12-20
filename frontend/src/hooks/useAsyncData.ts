import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, toApiError } from '../services/api'

export interface AsyncData<T> {
  data: T | null
  error: ApiError | null
  /** True while the latest request (for the current inputs) has not finished. */
  loading: boolean
  /** Load again (e.g. after a change or from a "Try again" button). */
  reload: () => void
  /** Replace the data locally after a successful update. */
  setData: (data: T) => void
}

interface Settled<T> {
  key: string
  data: T | null
  error: ApiError | null
}

/**
 * Loads data from an API call and tracks loading/error state.
 *
 * ``deps`` are the inputs of the request (filters, page...). They are serialised
 * into a key; ``loading`` simply means "no result for the current key yet", and
 * responses for an older key are ignored, so fast filter changes never show
 * stale results. The previous data stays visible while the next page loads.
 */
export function useAsyncData<T>(loader: () => Promise<T>, deps: unknown[]): AsyncData<T> {
  const [nonce, setNonce] = useState(0)
  const key = JSON.stringify([...deps, nonce])
  const [settled, setSettled] = useState<Settled<T>>({ key: '', data: null, error: null })
  const loaderRef = useRef(loader)
  const latestKey = useRef(key)

  useEffect(() => {
    loaderRef.current = loader
  })

  useEffect(() => {
    latestKey.current = key
    let cancelled = false
    loaderRef
      .current()
      .then((data) => {
        if (!cancelled) setSettled({ key, data, error: null })
      })
      .catch((caught: unknown) => {
        if (!cancelled) setSettled((current) => ({ key, data: current.data, error: toApiError(caught) }))
      })
    return () => {
      cancelled = true
    }
  }, [key])

  const reload = useCallback(() => setNonce((value) => value + 1), [])
  const setData = useCallback((data: T) => setSettled((current) => ({ ...current, data, error: null })), [])
  const loading = settled.key !== key
  return { data: settled.data, error: loading ? null : settled.error, loading, reload, setData }
}
