import { ArrowLeft, CircleCheck, CircleX, Flag, RefreshCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { DispatchPanel } from '../../components/ambulance/DispatchPanel'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { PriorityBadge, RequestStatusBadge } from '../../components/patient/RequestBadges'
import { RequestTimeline } from '../../components/patient/RequestTimeline'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePolling } from '../../hooks/usePolling'
import { useIsLive, useLiveReload } from '../../hooks/useRealtime'
import { eventRequestId } from '../../services/realtime/realtime.events'
import { ASSIGNMENT_EVENTS, EMERGENCY_EVENTS } from '../../services/realtime/realtime.types'
import { toApiError } from '../../services/api'
import {
  acceptRequest,
  completeRequest,
  declineRequest,
  getHospitalRequest,
} from '../../services/emergency.service'
import { REQUEST_TYPE_LABELS } from '../../types/emergency'
import { SEX_LABELS } from '../../types/patient'
import { CATEGORY_LABELS } from '../../types/resource'
import { formatDateTime } from '../../utils/format'

type Action = 'accept' | 'decline' | 'complete'
const ACTIONS: Record<
  Action,
  { title: string; label: string; field: string; minLength: number; tone: 'primary' | 'danger'; help: string }
> = {
  accept: {
    title: 'Accept this request?',
    label: 'Accept',
    field: 'Note for the patient (optional)',
    minLength: 0,
    tone: 'primary',
    help: 'Confirm your hospital can receive this patient. The patient sees your note.',
  },
  decline: {
    title: 'Decline this request?',
    label: 'Decline',
    field: 'Reason (required, shown to the patient)',
    minLength: 5,
    tone: 'danger',
    help: 'The patient is told and can ask another hospital.',
  },
  complete: {
    title: 'Mark as completed?',
    label: 'Mark completed',
    field: 'Note (optional)',
    minLength: 0,
    tone: 'primary',
    help: 'Use this once the patient has arrived and been received.',
  },
}
const ICONS = { accept: CircleCheck, decline: CircleX, complete: Flag }

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-slate-900">{children}</dd>
    </div>
  )
}

export default function HospitalRequestDetailsPage() {
  const { requestId = '' } = useParams()
  const { data, error, loading, reload, setData } = useAsyncData(
    () => getHospitalRequest(requestId),
    [requestId],
  )
  const [action, setAction] = useState<Action | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  useLiveReload(reload, {
    types: [...EMERGENCY_EVENTS, ...ASSIGNMENT_EVENTS, 'ambulance.requested'],
    match: (event) => eventRequestId(event) === requestId,
  })
  const live = useIsLive()
  usePolling(
    reload,
    20000,
    !live && (data?.status === 'pending_hospital_review' || data?.status === 'accepted'),
  )

  if (loading && !data) return <LoadingBlock label="Loading request…" />
  if (error && !data) return <ErrorBlock error={error} onRetry={reload} />
  if (!data) return null
  const shared = data.shared_medical_info
  const medical = shared
    ? [
        shared.age_years !== null && `${shared.age_years} years`,
        shared.sex && SEX_LABELS[shared.sex],
        shared.blood_group && `Blood group ${shared.blood_group}`,
        shared.medical_notes,
      ]
        .filter(Boolean)
        .join(' · ') || 'Shared, but the profile has no details'
    : 'Not shared by the patient'

  return (
    <div className="space-y-5">
      <Link
        to="/hospital/requests"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        All requests
      </Link>
      <PageHeader
        title={`Request ${data.request_number}`}
        badges={
          <>
            <RequestStatusBadge status={data.status} />
            <PriorityBadge priority={data.priority} />
          </>
        }
        description={`${REQUEST_TYPE_LABELS[data.request_type]} · received ${formatDateTime(data.created_at)}`}
        actions={
          <>
            <Button variant="secondary" onClick={reload} loading={loading} loadingText="Refreshing…">
              <RefreshCw className="size-4" aria-hidden="true" />
              Refresh
            </Button>
            {data.allowed_actions.map((name) => {
              const Icon = ICONS[name]
              return (
                <Button
                  key={name}
                  variant={name === 'decline' ? 'danger' : 'primary'}
                  onClick={() => setAction(name)}
                >
                  <Icon className="size-4" aria-hidden="true" />
                  {ACTIONS[name].label}
                </Button>
              )
            })}
          </>
        }
      />
      {notice && <Alert tone="success">{notice}</Alert>}
      {data.status === 'cancelled' && (
        <Alert tone="info" title="Cancelled by the patient">
          {data.cancellation_reason ?? 'No reason given.'}
        </Alert>
      )}
      {data.expires_at && (
        <Alert tone="warning">Expires if not answered by {formatDateTime(data.expires_at)}.</Alert>
      )}

      {(data.status === 'accepted' || data.ambulance.requested_at || data.ambulance.assignment_id) && (
        <DispatchPanel request={data} onChange={reload} />
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-3 font-semibold text-slate-900">Patient-provided information</h2>
          <dl className="space-y-2 text-sm">
            <Field label="Patient">
              {data.patient.full_name} · {data.patient.contact_phone}
            </Field>
            <Field label="Description">{data.description ?? '—'}</Field>
            <Field label="Symptoms">{data.symptoms_summary ?? '—'}</Field>
            <Field label="Additional information">{data.additional_info ?? '—'}</Field>
            <Field label="Resources requested">
              {data.required_resources.length
                ? data.required_resources.map((r) => CATEGORY_LABELS[r]).join(', ')
                : '—'}
            </Field>
            <Field label="Location">
              {data.latitude.toFixed(5)}, {data.longitude.toFixed(5)} · {data.distance_km} km from your hospital
              {data.location_address && ` · ${data.location_address}`}
            </Field>
            <Field label="Medical details">{medical}</Field>
            {data.hospital_note && <Field label="Your note">{data.hospital_note}</Field>}
            {data.decline_reason && <Field label="Decline reason">{data.decline_reason}</Field>}
          </dl>
          <p className="mt-4 text-xs text-slate-500">Urgency is patient-reported, not a clinical assessment.</p>
        </Card>
        <Card className="p-5">
          <h2 className="mb-4 font-semibold text-slate-900">Status history</h2>
          <RequestTimeline entries={data.history} />
        </Card>
      </div>

      {action && (
        <ReasonDialog
          title={ACTIONS[action].title}
          label={ACTIONS[action].field}
          confirmLabel={ACTIONS[action].label}
          minLength={ACTIONS[action].minLength}
          tone={ACTIONS[action].tone}
          onCancel={() => setAction(null)}
          onSubmit={async (text) => {
            try {
              const updated =
                action === 'accept'
                  ? await acceptRequest(data.id, text || undefined)
                  : action === 'decline'
                    ? await declineRequest(data.id, text)
                    : await completeRequest(data.id, text || undefined)
              setData(updated)
            } catch (caught) {
              throw toApiError(caught)
            }
            setNotice(`Recorded: ${ACTIONS[action].label}.`)
            setAction(null)
          }}
        >
          {ACTIONS[action].help}
        </ReasonDialog>
      )}
    </div>
  )
}
