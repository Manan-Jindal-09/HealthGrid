import { useCallback, useEffect, useRef, useState } from 'react'
import { toApiError } from '../services/api'
import { sendLocation } from '../services/ambulance.service'
import type { LocationResult } from '../types/ambulance'

export type SharingStatus = 'off' | 'requesting' | 'sharing' | 'denied' | 'unavailable'

export interface LocationSharing {
  status: SharingStatus
  /** Last fix the server accepted (server time) and its accuracy. */
  lastSentAt: string | null
  lastAccuracy: number | null
  /** Last server answer (e.g. ignored as out of order) or a send error. */
  lastResult: LocationResult | null
  error: string | null
  start: () => void
  stop: () => void
}

const DEFAULT_INTERVAL_SECONDS = 5

/**
 * Shares the device position for ONE active assignment, only after the operator
 * presses "Start sharing" (browser permission prompt), and stops when:
 * - the operator presses "Stop",
 * - ``enabled`` turns false (trip completed, cancelled or not yet accepted),
 * - the page unmounts (navigation, logout).
 * Updates are throttled to the interval the server suggests. Nothing is stored in
 * the browser, and no position is read while sharing is off.
 */
export function useLocationSharing(assignmentId: string, enabled: boolean): LocationSharing {
  const [status, setStatus] = useState<SharingStatus>('off')
  const [lastSentAt, setLastSentAt] = useState<string | null>(null)
  const [lastAccuracy, setLastAccuracy] = useState<number | null>(null)
  const [lastResult, setLastResult] = useState<LocationResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const watchId = useRef<number | null>(null)
  const nextAllowedAt = useRef(0)
  const inFlight = useRef(false)

  const clear = useCallback(() => {
    if (watchId.current !== null && 'geolocation' in navigator) {
      navigator.geolocation.clearWatch(watchId.current)
    }
    watchId.current = null
  }, [])

  const stop = useCallback(() => {
    clear()
    setStatus('off')
  }, [clear])

  const start = useCallback(() => {
    if (!enabled || watchId.current !== null) return
    if (!('geolocation' in navigator)) {
      setStatus('unavailable')
      setError('This browser cannot share its location.')
      return
    }
    setStatus('requesting')
    setError(null)
    nextAllowedAt.current = 0
    watchId.current = navigator.geolocation.watchPosition(
      (position) => {
        setStatus('sharing')
        const now = Date.now()
        if (inFlight.current || now < nextAllowedAt.current) return
        inFlight.current = true
        nextAllowedAt.current = now + DEFAULT_INTERVAL_SECONDS * 1000
        const { coords } = position
        sendLocation(assignmentId, {
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracy_meters: coords.accuracy,
          heading: coords.heading !== null && !Number.isNaN(coords.heading) ? coords.heading : null,
          speed_mps: coords.speed !== null && coords.speed >= 0 ? coords.speed : null,
          recorded_at: new Date(position.timestamp).toISOString(),
        })
          .then((result) => {
            setLastResult(result)
            setError(null)
            nextAllowedAt.current = Date.now() + result.next_interval_seconds * 1000
            if (result.accepted) {
              setLastSentAt(result.server_received_at)
              setLastAccuracy(coords.accuracy)
            }
          })
          .catch((caught) => {
            const apiError = toApiError(caught)
            setError(apiError.message)
            // The trip ended or sharing is no longer allowed: stop reading the GPS.
            if (apiError.status === 409 || apiError.status === 404 || apiError.status === 403) {
              clear()
              setStatus('off')
            }
          })
          .finally(() => {
            inFlight.current = false
          })
      },
      (failure) => {
        clear()
        if (failure.code === failure.PERMISSION_DENIED) {
          setStatus('denied')
          setError('Location permission was denied. Allow it in the browser settings to share your position.')
        } else {
          setStatus('unavailable')
          setError('The device could not determine its position. Try again outdoors or check GPS settings.')
        }
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 },
    )
  }, [assignmentId, enabled, clear])

  // Trip no longer trackable, or page closed: stop reading the GPS.
  useEffect(() => {
    if (!enabled) clear()
  }, [enabled, clear])
  useEffect(() => clear, [clear])

  return {
    status: enabled ? status : 'off',
    lastSentAt,
    lastAccuracy,
    lastResult,
    error,
    start,
    stop,
  }
}
