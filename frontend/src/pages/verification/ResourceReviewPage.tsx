import { ArrowLeft, ShieldAlert, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import {
  FreshnessBadge,
  HospitalStatusBadge,
  OperationalBadge,
  ResourceVerificationBadge,
} from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { toApiError } from '../../services/api'
import { getResourceForReview, reviewResource } from '../../services/verification.service'
import { RESOURCE_VERIFICATION_LABELS, type ResourceDecision } from '../../types/resource'
import { formatDateTime, timeAgo } from '../../utils/format'

const ACTION_LABELS = { requested: 'Verification requested', verified: 'Verified', disputed: 'Disputed', reset: 'Reset after capacity change' }

export default function ResourceReviewPage() {
  const { resourceId = '' } = useParams()
  const { data, error, loading, reload, setData } = useAsyncData(() => getResourceForReview(resourceId), [resourceId])
  const [decision, setDecision] = useState<ResourceDecision | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  if (loading && !data) return <LoadingBlock label="Loading resource…" />
  if (error) return <ErrorBlock error={error} onRetry={reload} />
  if (!data) return null
  const { resource } = data
  const counted = resource.tracking_mode === 'count'

  return (
    <div className="space-y-6">
      <Link to="/verification?tab=resources" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700">
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to the queue
      </Link>
      <PageHeader
        title={resource.resource_name}
        badges={
          <>
            <ResourceVerificationBadge status={resource.verification_status} />
            <FreshnessBadge status={resource.freshness_status} updatedAt={resource.last_updated_at} />
          </>
        }
        description={
          <span className="inline-flex flex-wrap items-center gap-2">
            {data.hospital_name}, {data.hospital_city} <HospitalStatusBadge status={data.hospital_verification_status} />
          </span>
        }
      />
      {notice && <Alert tone="success">{notice}</Alert>}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="font-semibold text-slate-900">Submitted values (version {resource.version})</h2>
          {counted ? (
            <dl className="mt-3 grid grid-cols-2 gap-3 text-sm">
              {[
                ['Total capacity', resource.total_quantity],
                ['Available', resource.available_quantity],
                ['Occupied', resource.occupied_quantity],
                ['Reserved', resource.reserved_quantity],
                ['Out of service', resource.out_of_service_quantity],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-slate-500">{label}</dt>
                  <dd className="text-lg font-semibold text-slate-900">
                    {value} <span className="text-sm font-normal text-slate-500">{resource.unit}</span>
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <div className="mt-3">{resource.operational_status && <OperationalBadge status={resource.operational_status} />}</div>
          )}
          <p className="mt-4 text-xs text-slate-500">
            Last reported {timeAgo(resource.last_updated_at)}
            {resource.last_updated_by_name && ` by ${resource.last_updated_by_name}`}. Verification covers the capacity,
            not day-to-day occupancy.
          </p>
          {data.allowed_decisions.length > 0 ? (
            <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-4">
              {data.allowed_decisions.includes('verify') && (
                <Button onClick={() => setDecision('verify')}>
                  <ShieldCheck className="size-4" aria-hidden="true" />
                  Mark verified
                </Button>
              )}
              {data.allowed_decisions.includes('dispute') && (
                <Button variant="danger" onClick={() => setDecision('dispute')}>
                  <ShieldAlert className="size-4" aria-hidden="true" />
                  Dispute
                </Button>
              )}
            </div>
          ) : (
            <p className="mt-4 text-sm text-slate-600">No decision is possible in the current status.</p>
          )}
        </Card>

        <Card className="p-5">
          <h2 className="mb-3 font-semibold text-slate-900">Review history</h2>
          {data.reviews.length === 0 ? (
            <p className="text-sm text-slate-600">No reviews yet.</p>
          ) : (
            <ol className="space-y-3 text-sm">
              {data.reviews.map((review) => (
                <li key={review.id} className="rounded-lg border border-slate-100 p-3">
                  <p className="font-medium text-slate-900">
                    {ACTION_LABELS[review.action]} · {RESOURCE_VERIFICATION_LABELS[review.new_status]}
                  </p>
                  <p className="text-xs text-slate-500">
                    {formatDateTime(review.created_at)} · {review.actor_name} · version {review.resource_version} ·
                    capacity {review.total_quantity}
                  </p>
                  {review.reason && <p className="mt-1 text-red-800">Reason: {review.reason}</p>}
                  {review.notes && <p className="mt-1 text-slate-700">{review.notes}</p>}
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>

      {decision && (
        <ReasonDialog
          title={decision === 'verify' ? 'Mark this resource verified?' : 'Dispute this resource?'}
          label={decision === 'verify' ? 'Note (optional)' : 'Reason (required, at least 10 characters)'}
          confirmLabel={decision === 'verify' ? 'Mark verified' : 'Dispute'}
          minLength={decision === 'verify' ? 0 : 10}
          tone={decision === 'verify' ? 'primary' : 'danger'}
          onCancel={() => setDecision(null)}
          onSubmit={async (text) => {
            try {
              const updated = await reviewResource(resource.id, {
                decision,
                version: resource.version,
                ...(decision === 'dispute' ? { reason: text } : text ? { notes: text } : {}),
              })
              setData(updated)
            } catch (caught) {
              throw toApiError(caught)
            }
            setNotice(decision === 'verify' ? 'Resource marked verified.' : 'Resource disputed. The hospital sees your reason.')
            setDecision(null)
          }}
        >
          {decision === 'verify'
            ? `You confirm the capacity of ${resource.total_quantity} ${resource.unit} (version ${resource.version}).`
            : 'The hospital sees your reason and can correct the capacity and ask again.'}
        </ReasonDialog>
      )}
    </div>
  )
}
