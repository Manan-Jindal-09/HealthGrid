import { HOSPITAL_STATUS_LABELS, REVIEW_ACTION_LABELS, type HospitalReviewEntry } from '../../types/hospital'
import { formatDateTime } from '../../utils/format'

/** Ordered list of verification steps, oldest first. */
export function ReviewTimeline({ entries }: { entries: HospitalReviewEntry[] }) {
  if (entries.length === 0) return <p className="text-sm text-slate-600">No verification steps yet.</p>
  return (
    <ol className="relative space-y-5 border-l border-slate-200 pl-5">
      {entries.map((entry) => (
        <li key={entry.id} className="relative">
          <span className="absolute -left-[1.6rem] top-1 size-3 rounded-full border-2 border-white bg-brand-600 ring-1 ring-brand-200" aria-hidden="true" />
          <p className="text-sm font-semibold text-slate-900">{REVIEW_ACTION_LABELS[entry.action]}</p>
          <p className="text-xs text-slate-500">
            {formatDateTime(entry.created_at)} ·{' '}
            {entry.actor_name ?? (entry.actor_role === 'verification_staff' ? 'HealthGrid verification staff' : 'Hospital administrator')}
            {' · '}Status: {HOSPITAL_STATUS_LABELS[entry.new_status]}
          </p>
          {entry.review_notes && <p className="mt-1 whitespace-pre-line text-sm text-slate-700">{entry.review_notes}</p>}
          {entry.rejection_reason && (
            <p className="mt-1 whitespace-pre-line text-sm text-red-800">Reason: {entry.rejection_reason}</p>
          )}
        </li>
      ))}
    </ol>
  )
}
