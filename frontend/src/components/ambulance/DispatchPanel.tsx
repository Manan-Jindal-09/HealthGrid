import { Ambulance, CircleCheck, Navigation, Siren } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { toApiError } from '../../services/api'
import { dispatchAmbulance, getEligibleAmbulances } from '../../services/ambulance.service'
import {
  AMBULANCE_TYPE_LABELS,
  ASSIGNMENT_STATUS_LABELS,
  CAPABILITY_LABELS,
  type AmbulanceCapability,
  type AssignmentStatus,
} from '../../types/ambulance'
import type { HospitalRequestDetail } from '../../types/emergency'
import { formatDateTime } from '../../utils/format'
import { Checkbox } from '../form/Checkbox'
import { TextAreaField } from '../form/TextAreaField'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../ui/DataStates'
import { formatAge } from '../../utils/location'
import { OperatorStatusBadge } from './AmbulanceBadges'

const CAPABILITIES = Object.keys(CAPABILITY_LABELS) as AmbulanceCapability[]
const CLOSED: string[] = ['rejected', 'completed', 'cancelled']

function Chooser({ request, onDispatched }: { request: HospitalRequestDetail; onDispatched: (id: string) => void }) {
  const [wanted, setWanted] = useState<AmbulanceCapability[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const { data, error: loadError, loading, reload } = useAsyncData(
    () => getEligibleAmbulances(request.id, { capability: wanted }),
    [request.id, wanted],
  )
  useLiveReload(reload, { types: ['ambulance.updated', 'ambulance.assignment_cancelled', 'ambulance.trip_completed'] })

  const toggle = (capability: AmbulanceCapability) =>
    setWanted((current) =>
      current.includes(capability) ? current.filter((c) => c !== capability) : [...current, capability],
    )

  const submit = async () => {
    if (!selected) return
    setBusy(true)
    setError(null)
    try {
      const created = await dispatchAmbulance(request.id, {
        ambulance_id: selected,
        required_capabilities: wanted,
        note: note.trim() || undefined,
      })
      onDispatched(created.id)
    } catch (caught) {
      setError(toApiError(caught).message)
      reload()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <fieldset>
        <legend className="mb-2 text-sm font-medium text-slate-800">Equipment needed (optional filter)</legend>
        <div className="grid gap-1 sm:grid-cols-2">
          {CAPABILITIES.map((capability) => (
            <Checkbox
              key={capability}
              label={CAPABILITY_LABELS[capability]}
              checked={wanted.includes(capability)}
              onChange={() => toggle(capability)}
            />
          ))}
        </div>
      </fieldset>
      {loading && !data ? (
        <LoadingBlock label="Checking your fleet…" />
      ) : loadError && !data ? (
        <ErrorBlock error={loadError} onRetry={reload} />
      ) : data && data.items.length === 0 ? (
        <EmptyBlock title="Your hospital has no ambulances yet">
          <Link to="/hospital/ambulances" className="text-brand-700 underline">
            Register an ambulance
          </Link>{' '}
          to dispatch it.
        </EmptyBlock>
      ) : (
        data && (
          <fieldset className="space-y-2">
            <legend className="mb-1 text-sm font-medium text-slate-800">
              Choose an ambulance (suitable first, then nearest to the patient)
            </legend>
            {data.items.map((item) => (
              <label
                key={item.ambulance.id}
                className={`flex gap-3 rounded-xl border p-3 text-sm ${
                  item.eligible ? 'cursor-pointer border-slate-200 bg-white hover:border-brand-300' : 'border-slate-200 bg-slate-50 text-slate-500'
                } ${selected === item.ambulance.id ? 'ring-2 ring-brand-500' : ''}`}
              >
                <input
                  type="radio"
                  name="ambulance"
                  value={item.ambulance.id}
                  disabled={!item.eligible}
                  checked={selected === item.ambulance.id}
                  onChange={() => setSelected(item.ambulance.id)}
                  className="mt-1"
                />
                <span className="flex-1 space-y-1">
                  <span className="flex flex-wrap items-center gap-2 font-medium text-slate-900">
                    {item.ambulance.ambulance_number} · {AMBULANCE_TYPE_LABELS[item.ambulance.ambulance_type]}
                    {item.operator && <OperatorStatusBadge status={item.operator.status} />}
                  </span>
                  <span className="block text-xs">
                    {item.operator ? `Crew: ${item.operator.full_name}` : 'No crew'} ·{' '}
                    {item.distance_km !== null
                      ? `${item.distance_km} km from the patient (${
                          item.location_source === 'gps'
                            ? `GPS ${formatAge(item.location_age_seconds ?? 0)}`
                            : 'from its station'
                        }, straight line)`
                      : 'distance unknown (no location recorded)'}
                  </span>
                  {item.reasons.length > 0 && (
                    <span className="block text-xs text-red-700">Not available: {item.reasons.join(' ')}</span>
                  )}
                </span>
              </label>
            ))}
          </fieldset>
        )
      )}
      <TextAreaField
        label="Note for the crew (optional, no medical details)"
        value={note}
        maxLength={300}
        onChange={(event) => setNote(event.target.value)}
        hint="For example the entrance or a landmark."
      />
      {error && <Alert tone="error">{error}</Alert>}
      <Button onClick={() => void submit()} disabled={!selected} loading={busy} loadingText="Dispatching…">
        <Navigation className="size-4" aria-hidden="true" />
        Dispatch selected ambulance
      </Button>
      <p className="text-xs text-slate-500">
        The crew must accept the assignment. HealthGrid never dispatches an ambulance automatically.
      </p>
    </div>
  )
}

/** Hospital request page: ambulance status, and the dispatch decision for accepted requests. */
export function DispatchPanel({ request, onChange }: { request: HospitalRequestDetail; onChange: () => void }) {
  const [open, setOpen] = useState(false)
  const info = request.ambulance
  const active = info.assignment_id && info.assignment_status && !CLOSED.includes(info.assignment_status)
  return (
    <Card className="space-y-3 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900">
        <Ambulance className="size-4 text-brand-700" aria-hidden="true" />
        Ambulance
      </h2>
      {info.requested_at && (
        <Alert tone="warning" title="The patient asked for an ambulance">
          Requested {formatDateTime(info.requested_at)}. Dispatching one is your decision.
        </Alert>
      )}
      {info.assignment_id && (
        <p className="text-sm">
          {active ? 'Current trip' : 'Last trip'}:{' '}
          <strong>{ASSIGNMENT_STATUS_LABELS[info.assignment_status as AssignmentStatus]}</strong> ·{' '}
          <Link className="text-brand-700 underline" to={`/hospital/ambulances/assignments/${info.assignment_id}`}>
            Open trip
          </Link>
        </p>
      )}
      {request.status !== 'accepted' ? (
        <p className="text-sm text-slate-600">An ambulance can be dispatched after you accept the request.</p>
      ) : active ? (
        <p className="flex items-center gap-1.5 text-sm text-emerald-800">
          <CircleCheck className="size-4" aria-hidden="true" />
          An ambulance is assigned to this request.
        </p>
      ) : open ? (
        <Chooser
          request={request}
          onDispatched={() => {
            setOpen(false)
            onChange()
          }}
        />
      ) : (
        <Button onClick={() => setOpen(true)}>
          <Siren className="size-4" aria-hidden="true" />
          Dispatch an ambulance
        </Button>
      )}
    </Card>
  )
}
