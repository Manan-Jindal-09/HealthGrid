import { useCallback, useState } from 'react'

export type GeolocationStatus = 'idle' | 'requesting' | 'granted' | 'denied' | 'unavailable'

/**
 * Browser location, asked for ONLY when ``request()`` is called from a user action.
 * Nothing is read in the background and nothing is stored here.
 */
export function useGeolocation() {
  const [status, setStatus] = useState<GeolocationStatus>('idle')
  const [position, setPosition] = useState<{ latitude: number; longitude: number } | null>(null)

  const request = useCallback((onSuccess?: (position: { latitude: number; longitude: number }) => void) => {
    if (!('geolocation' in navigator)) {
      setStatus('unavailable')
      return
    }
    setStatus('requesting')
    navigator.geolocation.getCurrentPosition(
      (result) => {
        const next = { latitude: result.coords.latitude, longitude: result.coords.longitude }
        setPosition(next)
        setStatus('granted')
        onSuccess?.(next)
      },
      (error) => setStatus(error.code === error.PERMISSION_DENIED ? 'denied' : 'unavailable'),
      { timeout: 10000, maximumAge: 60000 },
    )
  }, [])

  return { status, position, request }
}
