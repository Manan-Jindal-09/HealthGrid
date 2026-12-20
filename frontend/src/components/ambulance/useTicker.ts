import { useEffect, useState } from 'react'

/** Current time, refreshed every ``intervalMs`` (for second-level ages such as GPS). */
export function useTicker(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs])
  return now
}
