import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router'
import { AMBULANCE_TYPE_LABELS, type AssignmentSummary } from '../../types/ambulance'
import { formatDateTime } from '../../utils/format'
import { AssignmentStatusBadge } from './AmbulanceBadges'

/** Compact list of trips with a link per row. */
export function AssignmentList({ items, linkTo }: { items: AssignmentSummary[]; linkTo: (id: string) => string }) {
  return (
    <ul className="divide-y divide-slate-200 overflow-hidden rounded-2xl border border-slate-200 bg-white">
      {items.map((item) => (
        <li key={item.id}>
          <Link to={linkTo(item.id)} className="flex items-center gap-3 px-4 py-3 hover:bg-slate-50">
            <div className="min-w-0 flex-1 space-y-1">
              <p className="font-medium text-slate-900">
                {item.request_number} · Ambulance {item.ambulance_number}
              </p>
              <p className="text-xs text-slate-500">
                {AMBULANCE_TYPE_LABELS[item.ambulance_type]} · {item.hospital_name} · assigned{' '}
                {formatDateTime(item.assigned_at)}
              </p>
            </div>
            <AssignmentStatusBadge status={item.status} />
            <ChevronRight className="size-4 text-slate-400" aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ul>
  )
}
