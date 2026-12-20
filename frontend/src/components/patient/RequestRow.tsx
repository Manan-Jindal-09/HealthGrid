import { Link } from 'react-router'
import { REQUEST_TYPE_LABELS, type EmergencyRequestSummary } from '../../types/emergency'
import { formatDateTime, timeAgo } from '../../utils/format'
import { RequestStatusBadge } from './RequestBadges'

export function RequestRow({ request, base = '/patient/requests' }: { request: EmergencyRequestSummary; base?: string }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0">
        <Link to={`${base}/${request.id}`} className="font-semibold text-brand-700 hover:text-brand-800">
          {request.request_number}
        </Link>
        <p className="text-sm text-slate-600">
          {REQUEST_TYPE_LABELS[request.request_type]} · {request.hospital?.name ?? 'No hospital selected'}
        </p>
        <p className="text-xs text-slate-500">
          Created {formatDateTime(request.created_at)} · updated {timeAgo(request.updated_at)}
        </p>
      </div>
      <RequestStatusBadge status={request.status} />
    </li>
  )
}
