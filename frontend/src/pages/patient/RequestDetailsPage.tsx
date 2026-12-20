import { ArrowLeft, RefreshCw, Send, Sparkles, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { PatientAmbulanceCard } from '../../components/ambulance/PatientAmbulanceCard'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { PriorityBadge, RequestStatusBadge } from '../../components/patient/RequestBadges'
import { RequestTimeline } from '../../components/patient/RequestTimeline'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { Modal } from '../../components/ui/Modal'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePolling } from '../../hooks/usePolling'
import { useIsLive, useLiveReload } from '../../hooks/useRealtime'
import { eventRequestId } from '../../services/realtime/realtime.events'
import { ASSIGNMENT_EVENTS, EMERGENCY_EVENTS, channels } from '../../services/realtime/realtime.types'
import { toApiError } from '../../services/api'
import { searchHospitals } from '../../services/discovery.service'
import { cancelMyRequest, getMyRequest, selectHospitalForRequest } from '../../services/emergency.service'
import { REQUEST_TYPE_LABELS, type EmergencyRequestDetail } from '../../types/emergency'
import { CATEGORY_LABELS } from '../../types/resource'
import { formatDateTime, timeAgo } from '../../utils/format'

const POLL_MS = 20000

function StatusExplanation({ request }: { request: EmergencyRequestDetail }) {
  switch (request.status) {
    case 'submitted':
      return (
        <Alert tone="info" title="Submitted, no hospital selected">
          No hospital can see this request until you choose one.
        </Alert>
      )
    case 'pending_hospital_review':
      return (
        <Alert tone="info" title="Waiting for hospital review">
          {request.hospital?.name} has not answered yet. This is not an acceptance. If your condition is
          life-threatening, call emergency services now.
        </Alert>
      )
    case 'accepted':
      return (
        <Alert tone="success" title={`Accepted by ${request.hospital?.name ?? 'the hospital'}`}>
          {request.hospital_note ?? 'The hospital expects you. Call them if anything changes.'}
        </Alert>
      )
    case 'declined':
      return (
        <Alert tone="warning" title="Declined by the hospital">
          {request.decline_reason} You can create a new request for another hospital.
        </Alert>
      )
    case 'expired':
      return (
        <Alert tone="warning" title="Expired">
          Nobody responded in time. Create a new request or contact a hospital directly.
        </Alert>
      )
    case 'cancelled':
      return (
        <Alert tone="info" title="Cancelled">
          {request.cancellation_reason ?? 'You cancelled this request.'}
        </Alert>
      )
    case 'completed':
      return (
        <Alert tone="success" title="Completed">
          The hospital marked this request completed.
        </Alert>
      )
  }
}

function SelectHospitalDialog({
  request,
  onDone,
  onCancel,
}: {
  request: EmergencyRequestDetail
  onDone: (updated: EmergencyRequestDetail) => void
  onCancel: () => void
}) {
  const [query, setQuery] = useState('')
  const [error, setError] = useState<string | null>(null)
  const hospitals = useAsyncData(
    () =>
      searchHospitals({
        q: query.trim() || undefined,
        lat: Number(request.latitude.toFixed(3)),
        lng: Number(request.longitude.toFixed(3)),
        page_size: 8,
      }),
    [query],
  )
  return (
    <Modal title="Choose a hospital" onClose={onCancel}>
      <div className="space-y-3">
        {error && <Alert tone="error">{error}</Alert>}
        <label className="block text-sm font-medium text-slate-800">
          Search hospitals
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="mt-1 block w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <ul className="max-h-72 space-y-1 overflow-y-auto">
          {(hospitals.data?.items ?? []).map((hospital) => (
            <li key={hospital.id}>
              <button
                type="button"
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-left text-sm hover:bg-brand-50"
                onClick={async () => {
                  try {
                    onDone(await selectHospitalForRequest(request.id, hospital.id))
                  } catch (caught) {
                    setError(toApiError(caught).message)
                  }
                }}
              >
                <span className="font-medium">{hospital.name}</span>
                <span className="text-slate-500">
                  {' '}
                  · {hospital.city}
                  {hospital.distance_km !== null && ` · ${hospital.distance_km} km`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-slate-900">{children}</dd>
    </div>
  )
}

export default function RequestDetailsPage() {
  const { requestId = '' } = useParams()
  const routeState = useLocation().state as { justCreated?: boolean; sentTo?: string } | null
  const justCreated = Boolean(routeState?.justCreated)
  const sentTo = routeState?.sentTo
  const { data, error, loading, reload, setData } = useAsyncData(() => getMyRequest(requestId), [requestId])
  const [cancelling, setCancelling] = useState(false)
  const [choosing, setChoosing] = useState(false)
  // Live: status changes arrive over the WebSocket; the page then re-reads the request.
  useLiveReload(reload, {
    types: [...EMERGENCY_EVENTS, ...ASSIGNMENT_EVENTS, 'ambulance.requested'],
    channel: requestId ? channels.request(requestId) : null,
    match: (event) => eventRequestId(event) === requestId,
  })
  // Fallback while live updates are unavailable: poll an open request.
  const live = useIsLive()
  usePolling(reload, POLL_MS, Boolean(data?.is_active) && !live)

  if (loading && !data) return <LoadingBlock label="Loading request…" />
  if (error && !data) return <ErrorBlock error={error} onRetry={reload} />
  if (!data) return null

  return (
    <div className="space-y-5">
      <Link
        to="/patient/requests"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        My requests
      </Link>
      <PageHeader
        title={`Request ${data.request_number}`}
        badges={<RequestStatusBadge status={data.status} />}
        description={`${REQUEST_TYPE_LABELS[data.request_type]} · created ${formatDateTime(data.created_at)} · updated ${timeAgo(data.updated_at)}`}
        actions={
          <>
            <Button variant="secondary" onClick={reload} loading={loading} loadingText="Refreshing…">
              <RefreshCw className="size-4" aria-hidden="true" />
              Refresh
            </Button>
            {data.is_active && (
              <Link
                to={`/patient/matching/${data.id}`}
                className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-800"
              >
                <Sparkles className="size-4" aria-hidden="true" />
                {data.status === 'submitted' ? 'Find suitable hospitals' : 'Recommendations'}
              </Link>
            )}
            {data.allowed_actions.includes('select_hospital') && (
              <Button variant="secondary" onClick={() => setChoosing(true)}>
                <Send className="size-4" aria-hidden="true" />
                Choose a hospital
              </Button>
            )}
            {data.allowed_actions.includes('cancel') && (
              <Button variant="danger" onClick={() => setCancelling(true)}>
                <XCircle className="size-4" aria-hidden="true" />
                Cancel request
              </Button>
            )}
          </>
        }
      />
      {justCreated && (
        <Alert tone="success" title="Request submitted">
          Reference {data.request_number}. It has not been accepted yet; follow its status here.
          {data.status === 'submitted' && ' Use “Find suitable hospitals” to see ranked options, then choose one.'}
        </Alert>
      )}
      {sentTo && data.status === 'pending_hospital_review' && (
        <Alert tone="success" title={`Sent to ${sentTo}`}>
          The hospital has not answered yet. This page updates when it does.
        </Alert>
      )}
      <StatusExplanation request={data} />
      {data.is_active && <EmergencyNotice compact />}
      {error && <Alert tone="warning">Could not refresh: {error.message}</Alert>}
      <PatientAmbulanceCard request={data} onChange={reload} />

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-3 font-semibold text-slate-900">Details</h2>
          <dl className="space-y-2 text-sm">
            <Field label="Urgency">
              <PriorityBadge priority={data.priority} />
            </Field>
            <Field label="Hospital">
              {data.hospital
                ? `${data.hospital.name}, ${data.hospital.city} · ${data.hospital.emergency_phone ?? data.hospital.phone}`
                : 'Not selected'}
            </Field>
            <Field label="Description">{data.description ?? '—'}</Field>
            <Field label="Symptoms">{data.symptoms_summary ?? '—'}</Field>
            <Field label="Resources requested">
              {data.required_resources.length
                ? data.required_resources.map((r) => CATEGORY_LABELS[r]).join(', ')
                : '—'}
            </Field>
            <Field label="Location (you and the selected hospital only)">
              {data.latitude.toFixed(5)}, {data.longitude.toFixed(5)}
              {data.location_address && ` · ${data.location_address}`}
            </Field>
            <Field label="Contact phone">{data.contact_phone}</Field>
            <Field label="Medical details">{data.shares_medical_info ? 'Shared with the hospital' : 'Not shared'}</Field>
            {data.expires_at && <Field label="Expires if unanswered">{formatDateTime(data.expires_at)}</Field>}
          </dl>
        </Card>
        <Card className="p-5">
          <h2 className="mb-4 font-semibold text-slate-900">Status history</h2>
          <RequestTimeline entries={data.history} />
        </Card>
      </div>

      {cancelling && (
        <ReasonDialog
          title="Cancel this request?"
          label="Reason (optional)"
          confirmLabel="Cancel request"
          tone="danger"
          minLength={0}
          onCancel={() => setCancelling(false)}
          onSubmit={async (reason) => {
            try {
              setData(await cancelMyRequest(data.id, reason || undefined))
            } catch (caught) {
              throw toApiError(caught)
            }
            setCancelling(false)
          }}
        >
          The request stays in your history and the hospital sees that it was cancelled.
        </ReasonDialog>
      )}
      {choosing && (
        <SelectHospitalDialog
          request={data}
          onCancel={() => setChoosing(false)}
          onDone={(updated) => {
            setData(updated)
            setChoosing(false)
          }}
        />
      )}
    </div>
  )
}
