import { useEffect, useRef } from 'react'

/**
 * Calls ``callback`` every ``intervalMs`` while ``enabled`` and the browser tab is
 * visible. Stops when hidden (and refreshes once when the tab becomes visible again).
 * Stage 5 replaces this with WebSocket updates.
 */
export function usePolling(callback: () => void, intervalMs: number, enabled: boolean): void {
  const callbackRef = useRef(callback)
  useEffect(() => {
    callbackRef.current = callback
  })

  useEffect(() => {
    if (!enabled) return
    let timer: number | undefined
    const start = () => {
      if (timer === undefined) timer = window.setInterval(() => callbackRef.current(), intervalMs)
    }
    const stop = () => {
      if (timer !== undefined) window.clearInterval(timer)
      timer = undefined
    }
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        callbackRef.current()
        start()
      } else {
        stop()
      }
    }
    if (document.visibilityState === 'visible') start()
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      stop()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [enabled, intervalMs])
}
