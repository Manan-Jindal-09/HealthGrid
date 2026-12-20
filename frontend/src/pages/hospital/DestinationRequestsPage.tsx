import { useState } from 'react'
import { Link } from 'react-router'
import { DestinationChangeBadge } from '../../components/ambulance/DestinationChangeCard'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { toApiError } from '../../services/api'
import {
  approveDestinationChange,
  listHospitalDestinationChanges,
  rejectDestinationChange,
} from '../../services/ambulance.service'
import { DESTINATION_CHANGE_EVENTS } from '../../services/realtime/realtime.types'
import {
  AMBULANCE_TYPE_LABELS,
  ASSIGNMENT_STATUS_LABELS,
  CAPABILITY_LABELS,
  type DestinationChange,
} from '../../types/ambulance'
import { formatDateTime } from '../../utils/format'

/**
 * Destination changes that concern this hospital: proposed to it (approve or reject),
 * or about a trip it dispatched (it may veto a change someone else asked for).
 */
export default function DestinationRequestsPage() {
  const [pendingOnly, setPendingOnly] = useState(true)
  const { data, error, loading, reload } = useAsyncData(
    () => listHospitalDestinationChanges(pendingOnly),
    [pendingOnly],
  )
  const [approving, setApproving] = useState<DestinationChange | null>(null)
  const [rejecting, setRejecting] = useState<DestinationChange | null>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  useLiveReload(reload, { types: DESTINATION_CHANGE_EVENTS })

  return (
    <div>
      <PageHeader
        title="Destination requests"
        description="Requests to send an ambulance on its way to your hospital instead, and changes to trips your hospital dispatched. The destination changes only when the proposed hospital approves."
      />
      {notice && (
        <Alert tone="success" className="mb-4">
          {notice}
        </Alert>
      )}
      <div role="group" aria-label="Filter destination requests" className="mb-4 flex gap-2">
        {[true, false].map((value) => (
          <button
            key={String(value)}
            type="button"
            aria-pressed={pendingOnly === value}
            onClick={() => setPendingOnly(value)}
            className={`rounded-full px-3 py-1.5 text-sm font-medium ${
              pendingOnly === value ? 'bg-brand-700 text-white' : 'bg-white text-slate-700 ring-1 ring-slate-300'
            }`}
          >
            {value ? 'Waiting for review' : 'All'}
          </button>
        ))}
      </div>

      {loading && !data ? (
        <LoadingBlock label="Loading destination requests…" />
      ) : error && !data ? (
        <ErrorBlock error={error} onRetry={reload} />
      ) : !data || data.length === 0 ? (
        <EmptyBlock title={pendingOnly ? 'No destination request is waiting' : 'No destination requests yet'} />
      ) : (
        <ul className="space-y-4" aria-label="Destination requests">
          {data.map((change) => (
            <li key={change.id}>
              <Card className="space-y-3 p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-semibold text-slate-900">
                    {change.current_hospital.name} → {change.proposed_hospital.name}
                  </h2>
                  <DestinationChangeBadge status={change.status} />
                </div>
                {change.trip && (
                  <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
                    <div>
                      <dt className="inline text-slate-500">Ambulance: </dt>
                      <dd className="inline">
                        {change.trip.ambulance_number} · {AMBULANCE_TYPE_LABELS[change.trip.ambulance_type]}
                      </dd>
                    </div>
                    <div>
                      <dt className="inline text-slate-500">Trip: </dt>
                      <dd className="inline">{ASSIGNMENT_STATUS_LABELS[change.trip.assignment_status]}</dd>
                    </div>
                    <div>
                      <dt className="inline text-slate-500">Request: </dt>
                      <dd className="inline">
                        {change.trip.request_number} · priority {change.trip.priority} (patient-reported)
                      </dd>
                    </div>
                    {change.trip.straight_line_km_to_proposed !== null && (
                      <div>
                        <dt className="inline text-slate-500">Distance to you: </dt>
                        <dd className="inline">
                          {change.trip.straight_line_km_to_proposed} km straight line from the{' '}
                          {change.trip.distance_from === 'ambulance' ? 'ambulance' : 'pickup point'}
                        </dd>
                      </div>
                    )}
                    {change.trip.required_capabilities.length > 0 && (
                      <div className="sm:col-span-2">
                        <dt className="inline text-slate-500">Requested equipment: </dt>
                        <dd className="inline">
                          {change.trip.required_capabilities.map((c) => CAPABILITY_LABELS[c]).join(', ')}
                        </dd>
                      </div>
                    )}
                  </dl>
                )}
                <p className="text-sm text-slate-700">
                  <span className="text-slate-500">
                    {change.requester_label} · {formatDateTime(change.requested_at)}:
                  </span>{' '}
                  {change.reason}
                </p>
                {change.review_reason && (
                  <p className="text-sm text-slate-600">
                    {change.reviewer_label ?? 'Reviewer'}: {change.review_reason}
                  </p>
                )}
                <div className="flex flex-wrap gap-2">
                  {change.can_approve && (
                    <Button
                      onClick={() => {
                        setActionError(null)
                        setApproving(change)
                      }}
                    >
                      Approve
                    </Button>
                  )}
                  {change.can_reject && (
                    <Button variant="danger" onClick={() => setRejecting(change)}>
                      Reject
                    </Button>
                  )}
                  <Link
                    to={`/hospital/ambulances/assignments/${change.assignment_id}`}
                    className="inline-flex items-center rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Open trip
                  </Link>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}

      {approving && (
        <ConfirmDialog
          title={`Receive this patient at ${approving.proposed_hospital.name}?`}
          confirmLabel="Approve"
          busy={busy}
          error={actionError}
          onCancel={() => setApproving(null)}
          onConfirm={async () => {
            setBusy(true)
            setActionError(null)
            try {
              const result = await approveDestinationChange(approving.id)
              setApproving(null)
              setNotice(
                result.route_available === false
                  ? 'Approved. The ambulance now heads to your hospital. No road route is available right now, so no arrival time is shown.'
                  : 'Approved. The ambulance now heads to your hospital and the route was recalculated.',
              )
              reload()
            } catch (caught) {
              setActionError(toApiError(caught).message)
            } finally {
              setBusy(false)
            }
          }}
        >
          The ambulance is redirected from {approving.current_hospital.name} to your hospital at once. The crew,
          the patient and both hospitals are told. This cannot be undone here; a new change would need another
          request.
        </ConfirmDialog>
      )}
      {rejecting && (
        <ReasonDialog
          title="Reject this destination change?"
          label="Reason (required)"
          confirmLabel="Reject"
          tone="danger"
          onCancel={() => setRejecting(null)}
          onSubmit={async (text) => {
            try {
              await rejectDestinationChange(rejecting.id, text)
            } catch (caught) {
              throw toApiError(caught)
            }
            setRejecting(null)
            reload()
          }}
        >
          The ambulance keeps going to {rejecting.current_hospital.name}. The reason is shown to the trip&apos;s
          participants.
        </ReasonDialog>
      )}
    </div>
  )
}
