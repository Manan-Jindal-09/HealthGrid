import { Pencil, Power, PowerOff, RefreshCw, ShieldCheck } from 'lucide-react'
import type { Resource } from '../../types/resource'
import { formatDateTime, timeAgo } from '../../utils/format'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'
import { ActiveBadge, FreshnessBadge, OperationalBadge, ResourceVerificationBadge } from './StatusBadges'

interface ResourceCardProps {
  resource: Resource
  typeLabel: string
  canRequestVerification: boolean
  onUpdate: () => void
  onEdit: () => void
  onToggleActive: () => void
  onRequestVerification: () => void
}

function UsageBar({ resource }: { resource: Resource }) {
  const total = Math.max(resource.total_quantity, 1)
  const segments = [
    { value: resource.occupied_quantity, className: 'bg-slate-500' },
    { value: resource.reserved_quantity, className: 'bg-amber-400' },
    { value: resource.out_of_service_quantity, className: 'bg-red-300' },
  ]
  return (
    <div
      role="img"
      aria-label={`${resource.available_quantity} of ${resource.total_quantity} available`}
      className="flex h-2 overflow-hidden rounded-full bg-emerald-200"
    >
      {segments.map((segment, index) => (
        <span key={index} className={segment.className} style={{ width: `${(segment.value / total) * 100}%` }} />
      ))}
    </div>
  )
}

export function ResourceCard({
  resource,
  typeLabel,
  canRequestVerification,
  onUpdate,
  onEdit,
  onToggleActive,
  onRequestVerification,
}: ResourceCardProps) {
  const counted = resource.tracking_mode === 'count'
  return (
    <Card className={`flex flex-col p-5 ${resource.is_active ? '' : 'opacity-75'}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-semibold text-slate-900">{resource.resource_name}</h3>
          <p className="text-xs text-slate-500">{typeLabel}</p>
        </div>
        {!resource.is_active && <ActiveBadge active={false} />}
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <FreshnessBadge status={resource.freshness_status} updatedAt={resource.last_updated_at} />
        <ResourceVerificationBadge status={resource.verification_status} />
      </div>

      {counted ? (
        <div className="mt-4 space-y-2">
          <p className="text-3xl font-bold text-slate-900">
            {resource.available_quantity}
            <span className="text-base font-medium text-slate-500">
              {' '}
              of {resource.total_quantity} {resource.unit} available
            </span>
          </p>
          <UsageBar resource={resource} />
          <p className="text-xs text-slate-600">
            {resource.occupied_quantity} occupied · {resource.reserved_quantity} reserved ·{' '}
            {resource.out_of_service_quantity} out of service
          </p>
        </div>
      ) : (
        <div className="mt-4">
          {resource.operational_status && <OperationalBadge status={resource.operational_status} />}
        </div>
      )}

      {resource.verification_feedback && (
        <p
          className={`mt-3 rounded-lg px-3 py-2 text-xs ${
            resource.verification_status === 'disputed' ? 'bg-red-50 text-red-900' : 'bg-emerald-50 text-emerald-900'
          }`}
        >
          Reviewer: {resource.verification_feedback}
        </p>
      )}

      <p className="mt-3 text-xs text-slate-500">
        Updated {timeAgo(resource.last_updated_at)}
        {resource.last_updated_by_name && ` by ${resource.last_updated_by_name}`}
        {resource.last_verified_at && ` · Verified ${formatDateTime(resource.last_verified_at)}`}
      </p>

      <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-4">
        <Button onClick={onUpdate} disabled={!resource.is_active} aria-label={`Update availability of ${resource.resource_name}`}>
          <RefreshCw className="size-4" aria-hidden="true" />
          Update
        </Button>
        <Button variant="secondary" onClick={onEdit} aria-label={`Edit ${resource.resource_name}`}>
          <Pencil className="size-4" aria-hidden="true" />
          Edit
        </Button>
        {canRequestVerification && (
          <Button variant="secondary" onClick={onRequestVerification} aria-label={`Request verification of ${resource.resource_name}`}>
            <ShieldCheck className="size-4" aria-hidden="true" />
            Request verification
          </Button>
        )}
        <Button
          variant="secondary"
          onClick={onToggleActive}
          aria-label={`${resource.is_active ? 'Deactivate' : 'Reactivate'} ${resource.resource_name}`}
        >
          {resource.is_active ? <PowerOff className="size-4" aria-hidden="true" /> : <Power className="size-4" aria-hidden="true" />}
          {resource.is_active ? 'Deactivate' : 'Reactivate'}
        </Button>
      </div>
    </Card>
  )
}
