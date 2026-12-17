import { RefreshCw, Wifi, WifiOff } from 'lucide-react'
import { useRealtime } from '../hooks/useRealtime'
import { formatDateTime } from '../utils/format'

/**
 * Small live-update indicator in the header. Text, not colour alone. Never says
 * "Live" unless the socket is connected; otherwise the page shows the last data
 * it fetched and keeps its manual refresh buttons.
 */
export function RealtimeStatus() {
  const { state, lastConnectedAt, retry } = useRealtime()
  if (state === 'idle') return null

  const offline = state === 'disconnected' || state === 'error'
  const label =
    state === 'connected'
      ? 'Live updates on'
      : state === 'connecting'
        ? 'Connecting to live updates…'
        : state === 'reconnecting'
          ? 'Reconnecting…'
          : 'Offline — showing latest available data'
  const short = state === 'connected' ? 'Live' : offline ? 'Offline' : 'Connecting…'
  const since = offline && lastConnectedAt ? ` (last live ${formatDateTime(lastConnectedAt.toISOString())})` : ''

  return (
    <div
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
        state === 'connected'
          ? 'bg-emerald-50 text-emerald-800'
          : offline
            ? 'bg-amber-50 text-amber-900'
            : 'bg-slate-100 text-slate-700'
      }`}
    >
      {state === 'connected' ? (
        <Wifi className="size-3.5" aria-hidden="true" />
      ) : offline ? (
        <WifiOff className="size-3.5" aria-hidden="true" />
      ) : (
        <RefreshCw className="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      )}
      {/* Short text on phones; the full status is always available to screen readers. */}
      <span aria-hidden="true" className="sm:hidden">
        {short}
      </span>
      <span className="sr-only sm:not-sr-only">
        {label}
        {since}
      </span>
      {offline && (
        <button type="button" onClick={retry} className="ml-1 underline underline-offset-2 hover:no-underline">
          Reconnect
        </button>
      )}
    </div>
  )
}
