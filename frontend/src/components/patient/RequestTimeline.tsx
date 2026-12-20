import { STATUS_LABELS, type StatusHistoryEntry } from '../../types/emergency'
import { formatDateTime } from '../../utils/format'

/** Chronological status history of an emergency request. */
export function RequestTimeline({ entries }: { entries: StatusHistoryEntry[] }) {
  if (entries.length === 0) return <p className="text-sm text-slate-600">No status changes yet.</p>
  return (
    <ol className="relative space-y-5 border-l border-slate-200 pl-5" aria-label="Status history">
      {entries.map((entry) => (
        <li key={entry.id} className="relative">
          <span
            className="absolute -left-[1.6rem] top-1 size-3 rounded-full border-2 border-white bg-brand-600 ring-1 ring-brand-200"
            aria-hidden="true"
          />
          <p className="text-sm font-semibold text-slate-900">{STATUS_LABELS[entry.new_status]}</p>
          <p className="text-xs text-slate-500">
            {formatDateTime(entry.created_at)} · {entry.actor_label}
          </p>
          {entry.change_reason && <p className="mt-1 text-sm text-slate-700">{entry.change_reason}</p>}
        </li>
      ))}
    </ol>
  )
}
