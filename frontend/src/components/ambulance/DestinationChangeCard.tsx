import { ArrowRightLeft, CheckCircle2, Clock, Hospital, XCircle } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { toApiError } from '../../services/api'
import {
  cancelDestinationChange,
  getDestinationOptions,
  listDestinationChanges,
  rejectDestinationChange,
  requestDestinationChange,
} from '../../services/ambulance.service'
import { DESTINATION_CHANGE_EVENTS, channels } from '../../services/realtime/realtime.types'
import {
  DESTINATION_CHANGE_STATUS_LABELS,
  type AssignmentDetail,
  type DestinationChange,
  type DestinationChangeStatus,
} from '../../types/ambulance'
import { formatDateTime } from '../../utils/format'
import { SelectField } from '../form/SelectField'
import { TextAreaField } from '../form/TextAreaField'
import { ReasonDialog } from '../hospital/ReasonDialog'
import { Alert } from '../ui/Alert'
import { Badge, type BadgeTone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'
import { ConfirmDialog } from '../ui/ConfirmDialog'
import { ErrorBlock, LoadingBlock } from '../ui/DataStates'
import { Modal } from '../ui/Modal'

const STATUS_TONES: Record<DestinationChangeStatus, BadgeTone> = {
  pending: 'warning',
  approved: 'success',
  rejected: 'danger',
  cancelled: 'neutral',
  superseded: 'neutral',
}
const STATUS_ICONS = {
  pending: Clock,
  approved: CheckCircle2,
  rejected: XCircle,
  cancelled: XCircle,
  superseded: XCircle,
}

export function DestinationChangeBadge({ status }: { status: DestinationChangeStatus }) {
  return (
    <Badge
      tone={STATUS_TONES[status]}
      icon={STATUS_ICONS[status]}
      label={DESTINATION_CHANGE_STATUS_LABELS[status]}
      context="Destination change"
    />
  )
}

/**
 * Destination changes for one trip, inside the shared TripPanel. Participants may ask
 * for another destination; only the proposed hospital can approve it (on its own
 * review page). The server decides every permission (`can_*` flags).
 */
export function DestinationChangeCard({
  detail,
  onDestinationChanged,
}: {
  detail: AssignmentDetail
  onDestinationChanged: () => void
}) {
  const changes = useAsyncData(() => listDestinationChanges(detail.id), [detail.id, detail.version])
  const [asking, setAsking] = useState(false)
  const [withdrawing, setWithdrawing] = useState<DestinationChange | null>(null)
  const [vetoing, setVetoing] = useState<DestinationChange | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useLiveReload(
    () => {
      changes.reload()
      onDestinationChanged()
    },
    {
      types: DESTINATION_CHANGE_EVENTS,
      channel: channels.assignment(detail.id),
      match: (event) => (event.data as { assignment_id?: string }).assignment_id === detail.id,
    },
  )

  const list = changes.data ?? []
  const pending = list.find((change) => change.status === 'pending')
  const canAsk = detail.can_request_destination_change && !pending

  return (
    <Card className="space-y-3 p-4">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900">
        <ArrowRightLeft className="size-4 text-brand-700" aria-hidden="true" />
        Destination
      </h2>
      <p className="text-sm text-slate-700">
        <Hospital className="mr-1 inline size-4 text-slate-500" aria-hidden="true" />
        Going to <strong>{detail.hospital.name}</strong>
        {detail.hospital.city && `, ${detail.hospital.city}`}
        {detail.destination_changed_at && (
          <span className="text-slate-500"> (changed {formatDateTime(detail.destination_changed_at)})</span>
        )}
      </p>
      {detail.dispatching_hospital.id !== detail.hospital.id && (
        <p className="text-xs text-slate-600">Dispatched by {detail.dispatching_hospital.name}.</p>
      )}
      {error && <Alert tone="error">{error}</Alert>}

      {changes.loading && !changes.data ? (
        <LoadingBlock label="Loading destination changes…" />
      ) : changes.error && !changes.data ? (
        <ErrorBlock error={changes.error} onRetry={changes.reload} />
      ) : list.length === 0 ? (
        <p className="text-sm text-slate-600">No destination change has been requested.</p>
      ) : (
        <ul className="space-y-3" aria-label="Destination change requests">
          {list.map((change) => (
            <li key={change.id} className="rounded-xl border border-slate-200 p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-slate-900">To {change.proposed_hospital.name}</span>
                <DestinationChangeBadge status={change.status} />
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Asked by {change.requester_label} · {formatDateTime(change.requested_at)}
              </p>
              <p className="mt-1 text-slate-700">{change.reason}</p>
              {change.status === 'pending' && (
                <p className="mt-1 text-xs text-slate-600">
                  The destination stays {change.current_hospital.name} until {change.proposed_hospital.name}{' '}
                  approves.
                </p>
              )}
              {change.review_reason && (
                <p className="mt-1 text-xs text-slate-600">
                  {change.reviewer_label ?? 'Reviewer'}: {change.review_reason}
                </p>
              )}
              {(change.can_cancel || change.can_reject) && (
                <div className="mt-2 flex flex-wrap gap-2">
                  {change.can_cancel && (
                    <Button variant="secondary" disabled={busy} onClick={() => setWithdrawing(change)}>
                      Withdraw request
                    </Button>
                  )}
                  {change.can_reject && !change.can_approve && (
                    <Button variant="danger" disabled={busy} onClick={() => setVetoing(change)}>
                      Reject
                    </Button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {canAsk && (
        <Button variant="secondary" onClick={() => setAsking(true)}>
          Request a different hospital
        </Button>
      )}

      {asking && (
        <RequestDestinationDialog
          detail={detail}
          onClose={() => setAsking(false)}
          onCreated={() => {
            setAsking(false)
            changes.reload()
          }}
        />
      )}
      {withdrawing && (
        <ConfirmDialog
          title="Withdraw this request?"
          confirmLabel="Withdraw"
          busy={busy}
          error={error}
          onCancel={() => {
            setWithdrawing(null)
            setError(null)
          }}
          onConfirm={async () => {
            setBusy(true)
            setError(null)
            try {
              await cancelDestinationChange(withdrawing.id)
              setWithdrawing(null)
              changes.reload()
            } catch (caught) {
              setError(toApiError(caught).message)
            } finally {
              setBusy(false)
            }
          }}
        >
          The ambulance keeps going to {withdrawing.current_hospital.name}.
        </ConfirmDialog>
      )}
      {vetoing && (
        <ReasonDialog
          title="Reject this destination change?"
          label="Reason (required)"
          confirmLabel="Reject"
          tone="danger"
          onCancel={() => setVetoing(null)}
          onSubmit={async (text) => {
            try {
              await rejectDestinationChange(vetoing.id, text)
            } catch (caught) {
              throw toApiError(caught)
            }
            setVetoing(null)
            changes.reload()
          }}
        >
          The ambulance keeps going to {vetoing.current_hospital.name}. The reason is shown to the trip&apos;s
          participants.
        </ReasonDialog>
      )}
    </Card>
  )
}

function RequestDestinationDialog({
  detail,
  onClose,
  onCreated,
}: {
  detail: AssignmentDetail
  onClose: () => void
  onCreated: () => void
}) {
  const options = useAsyncData(() => getDestinationOptions(detail.id), [detail.id])
  const [hospitalId, setHospitalId] = useState('')
  const [reason, setReason] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ hospital?: string; reason?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const errors: { hospital?: string; reason?: string } = {}
    if (!hospitalId) errors.hospital = 'Choose a hospital.'
    if (reason.trim().length < 5) errors.reason = 'Enter at least 5 characters.'
    setFieldErrors(errors)
    if (errors.hospital || errors.reason) return
    setBusy(true)
    setError(null)
    try {
      await requestDestinationChange(detail.id, { proposed_hospital_id: hospitalId, reason: reason.trim() })
      onCreated()
    } catch (caught) {
      setError(toApiError(caught).message)
      setBusy(false)
    }
  }

  return (
    <Modal
      title="Request a different hospital"
      description="The proposed hospital reviews the request. Nothing changes until it approves."
      onClose={onClose}
    >
      <form noValidate onSubmit={submit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        {options.loading && !options.data ? (
          <LoadingBlock label="Loading hospitals…" />
        ) : options.error && !options.data ? (
          <ErrorBlock error={options.error} onRetry={options.reload} />
        ) : (options.data ?? []).length === 0 ? (
          <Alert tone="info">No other approved hospital is available on HealthGrid.</Alert>
        ) : (
          <SelectField
            label="Hospital"
            value={hospitalId}
            error={fieldErrors.hospital}
            onChange={(event) => setHospitalId(event.target.value)}
            hint="Approved hospitals, nearest first (straight-line distance)."
          >
            <option value="">Choose a hospital…</option>
            {(options.data ?? []).map((option) => (
              <option key={option.hospital_id} value={option.hospital_id}>
                {option.name}
                {option.city ? `, ${option.city}` : ''}
                {option.straight_line_km !== null ? ` · ${option.straight_line_km} km` : ''}
                {option.is_simulated ? ' (synthetic)' : ''}
              </option>
            ))}
          </SelectField>
        )}
        <TextAreaField
          label="Reason"
          value={reason}
          maxLength={500}
          error={fieldErrors.reason}
          hint="Shown to the hospitals and the crew. Do not include medical details."
          onChange={(event) => setReason(event.target.value)}
        />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" loading={busy} loadingText="Sending…">
            Send request
          </Button>
        </div>
      </form>
    </Modal>
  )
}
