import type { CategoryAvailability } from '../../types/hospital'
import { FreshnessBadge } from '../hospital/StatusBadges'

const KEY_CATEGORIES = ['general_beds', 'icu_beds', 'ventilators', 'oxygen_support', 'emergency_facilities']

/** Compact per-category availability with its freshness. Hospital-reported values. */
export function AvailabilitySummary({ summary, all = false }: { summary: CategoryAvailability[]; all?: boolean }) {
  const shown = all ? summary : summary.filter((item) => KEY_CATEGORIES.includes(item.category))
  if (shown.length === 0) return <p className="text-xs text-slate-500">No resource availability reported yet.</p>
  return (
    <ul className="grid gap-2 sm:grid-cols-2">
      {shown.map((item) => (
        <li key={item.category} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs">
          <span>
            <span className="font-semibold text-slate-800">{item.label}: </span>
            {item.tracking_mode === 'status'
              ? `${item.operational_count} of ${item.resource_count} operational`
              : `${item.available_quantity} of ${item.total_quantity} available`}
          </span>
          <FreshnessBadge status={item.freshness_status} updatedAt={item.oldest_update_at} />
        </li>
      ))}
    </ul>
  )
}
