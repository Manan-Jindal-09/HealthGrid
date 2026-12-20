import { Plus, Power, Wrench } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import {
  AmbulanceStatusBadge,
  LocationFreshness,
  OperatorStatusBadge,
} from '../../components/ambulance/AmbulanceBadges'
import { Checkbox } from '../../components/form/Checkbox'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { SyntheticBadge } from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { Modal } from '../../components/ui/Modal'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { toApiError } from '../../services/api'
import {
  createAmbulance,
  listFleet,
  listFleetOperators,
  reinstateOperator,
  setAmbulanceActive,
  setCrew,
  setOutOfService,
  suspendOperator,
} from '../../services/ambulance.service'
import { ASSIGNMENT_EVENTS } from '../../services/realtime/realtime.types'
import {
  AMBULANCE_TYPE_LABELS,
  CAPABILITY_LABELS,
  type Ambulance,
  type AmbulanceCapability,
  type AmbulanceType,
  type FleetOperator,
} from '../../types/ambulance'

const TYPES = Object.keys(AMBULANCE_TYPE_LABELS) as AmbulanceType[]
const CAPABILITIES = Object.keys(CAPABILITY_LABELS) as AmbulanceCapability[]

function AddAmbulanceDialog({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [number, setNumber] = useState('')
  const [registration, setRegistration] = useState('')
  const [type, setType] = useState<AmbulanceType>('bls')
  const [capacity, setCapacity] = useState('1')
  const [capabilities, setCapabilities] = useState<AmbulanceCapability[]>([])
  const [lat, setLat] = useState('')
  const [lon, setLon] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if ((lat === '') !== (lon === '')) {
      setError('Give both station latitude and longitude, or neither.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await createAmbulance({
        ambulance_number: number,
        vehicle_registration_number: registration,
        ambulance_type: type,
        capacity: Number(capacity),
        capabilities,
        ...(lat !== '' ? { base_latitude: Number(lat), base_longitude: Number(lon) } : {}),
      })
      onCreated()
    } catch (caught) {
      setError(toApiError(caught).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="Register an ambulance" onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <Alert tone="error">{error}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Ambulance number" value={number} onChange={(e) => setNumber(e.target.value)} required placeholder="AMB-101" />
          <TextField
            label="Vehicle registration number"
            value={registration}
            onChange={(e) => setRegistration(e.target.value)}
            required
            placeholder="MH12 AB 1234"
          />
          <SelectField label="Type" value={type} onChange={(e) => setType(e.target.value as AmbulanceType)}>
            {TYPES.map((value) => (
              <option key={value} value={value}>
                {AMBULANCE_TYPE_LABELS[value]}
              </option>
            ))}
          </SelectField>
          <TextField label="Patient capacity" type="number" min={1} max={10} value={capacity} onChange={(e) => setCapacity(e.target.value)} />
          <TextField label="Station latitude (optional)" inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} />
          <TextField label="Station longitude (optional)" inputMode="decimal" value={lon} onChange={(e) => setLon(e.target.value)} />
        </div>
        <fieldset>
          <legend className="mb-2 text-sm font-medium text-slate-800">Equipment on board</legend>
          <div className="grid gap-1 sm:grid-cols-2">
            {CAPABILITIES.map((capability) => (
              <Checkbox
                key={capability}
                label={CAPABILITY_LABELS[capability]}
                checked={capabilities.includes(capability)}
                onChange={() =>
                  setCapabilities((current) =>
                    current.includes(capability) ? current.filter((c) => c !== capability) : [...current, capability],
                  )
                }
              />
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-500">Record only equipment that is really on board. It is not independently verified.</p>
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={busy} loadingText="Saving…">
            Register ambulance
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function AmbulanceCard({
  ambulance,
  operators,
  onChanged,
}: {
  ambulance: Ambulance
  operators: FleetOperator[]
  onChanged: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const run = async (call: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await call()
      onChanged()
    } catch (caught) {
      setError(toApiError(caught).message)
    } finally {
      setBusy(false)
    }
  }
  const onTrip = ambulance.active_assignment_id !== null
  const crewOptions = operators.filter(
    (o) => o.status !== 'suspended' && (o.ambulance_id === null || o.ambulance_id === ambulance.id),
  )
  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-slate-900">{ambulance.ambulance_number}</h3>
        <AmbulanceStatusBadge status={ambulance.status} />
        {!ambulance.is_active && <span className="text-xs font-medium text-slate-500">Deactivated</span>}
        {ambulance.is_simulated && <SyntheticBadge />}
      </div>
      <p className="text-sm text-slate-600">
        {AMBULANCE_TYPE_LABELS[ambulance.ambulance_type]} · {ambulance.vehicle_registration_number} · capacity{' '}
        {ambulance.capacity}
      </p>
      <p className="text-xs text-slate-500">
        {ambulance.capabilities.map((c) => CAPABILITY_LABELS[c]).join(', ') || 'No equipment recorded'}
      </p>
      {onTrip ? (
        <div className="space-y-2">
          <LocationFreshness location={ambulance.last_location} staleAfterSeconds={60} />
          <p className="text-sm">
            On a trip ·{' '}
            <Link className="text-brand-700 underline" to={`/hospital/ambulances/assignments/${ambulance.active_assignment_id}`}>
              Open trip
            </Link>
          </p>
        </div>
      ) : (
        <SelectField
          label="Crew (operator)"
          value={ambulance.operator?.id ?? ''}
          disabled={busy || !ambulance.is_active}
          onChange={(e) => void run(() => setCrew(ambulance.id, e.target.value || null))}
        >
          <option value="">No operator</option>
          {crewOptions.map((o) => (
            <option key={o.id} value={o.id}>
              {o.full_name}
            </option>
          ))}
        </SelectField>
      )}
      {error && <Alert tone="error">{error}</Alert>}
      {!onTrip && (
        <div className="flex flex-wrap gap-2">
          {ambulance.is_active && (
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => void run(() => setOutOfService(ambulance.id, ambulance.status !== 'out_of_service'))}
            >
              <Wrench className="size-4" aria-hidden="true" />
              {ambulance.status === 'out_of_service' ? 'Back in service' : 'Mark out of service'}
            </Button>
          )}
          <Button variant="secondary" disabled={busy} onClick={() => void run(() => setAmbulanceActive(ambulance.id, !ambulance.is_active))}>
            <Power className="size-4" aria-hidden="true" />
            {ambulance.is_active ? 'Deactivate' : 'Reactivate'}
          </Button>
        </div>
      )}
    </Card>
  )
}

function OperatorsTable({ operators, onChanged }: { operators: FleetOperator[]; onChanged: (rows: FleetOperator[]) => void }) {
  const [suspending, setSuspending] = useState<FleetOperator | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (operators.length === 0) {
    return (
      <EmptyBlock title="No operators in your fleet yet">
        Operators join through a one-time invitation created by HealthGrid staff:{' '}
        <code className="text-xs">python -m app.cli invite-operator --email … --hospital …</code>
      </EmptyBlock>
    )
  }
  return (
    <div className="space-y-2">
      {error && <Alert tone="error">{error}</Alert>}
      <ul className="divide-y divide-slate-200 rounded-2xl border border-slate-200 bg-white">
        {operators.map((operator) => (
          <li key={operator.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <p className="font-medium text-slate-900">{operator.full_name}</p>
              <p className="text-xs text-slate-500">
                {operator.email}
                {operator.phone && ` · ${operator.phone}`}
                {operator.ambulance_number && ` · crews ${operator.ambulance_number}`}
              </p>
              {operator.suspended_reason && <p className="text-xs text-red-700">Suspended: {operator.suspended_reason}</p>}
            </div>
            <OperatorStatusBadge status={operator.status} />
            {operator.status === 'suspended' ? (
              <Button
                variant="secondary"
                onClick={async () => {
                  try {
                    onChanged(await reinstateOperator(operator.id))
                  } catch (caught) {
                    setError(toApiError(caught).message)
                  }
                }}
              >
                Reinstate
              </Button>
            ) : (
              <Button variant="secondary" disabled={operator.active_assignment_id !== null} onClick={() => setSuspending(operator)}>
                Suspend
              </Button>
            )}
          </li>
        ))}
      </ul>
      {suspending && (
        <ReasonDialog
          title={`Suspend ${suspending.full_name}?`}
          label="Reason (required)"
          confirmLabel="Suspend"
          minLength={5}
          tone="danger"
          onCancel={() => setSuspending(null)}
          onSubmit={async (reason) => {
            try {
              onChanged(await suspendOperator(suspending.id, reason))
            } catch (caught) {
              throw toApiError(caught)
            }
            setSuspending(null)
          }}
        >
          A suspended operator receives no assignments and is removed from their ambulance.
        </ReasonDialog>
      )}
    </div>
  )
}

export default function AmbulanceFleetPage() {
  const fleet = useAsyncData(listFleet, [])
  const operators = useAsyncData(listFleetOperators, [])
  const [adding, setAdding] = useState(false)
  const reloadAll = () => {
    fleet.reload()
    operators.reload()
  }
  useLiveReload(reloadAll, { types: ['ambulance.updated', ...ASSIGNMENT_EVENTS] })

  return (
    <div className="space-y-6">
      <PageHeader
        title="Ambulance fleet"
        description="Your hospital's ambulances and crews. Dispatch happens from an accepted emergency request."
        actions={
          <>
            <Link to="/hospital/ambulances/assignments" className="inline-flex items-center rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50">
              Trips
            </Link>
            <Button onClick={() => setAdding(true)}>
              <Plus className="size-4" aria-hidden="true" />
              Register ambulance
            </Button>
          </>
        }
      />
      {fleet.loading && !fleet.data ? (
        <LoadingBlock label="Loading fleet…" />
      ) : fleet.error && !fleet.data ? (
        <ErrorBlock error={fleet.error} onRetry={fleet.reload} />
      ) : fleet.data && fleet.data.length === 0 ? (
        <EmptyBlock title="No ambulances registered">Register your first ambulance to dispatch it to accepted requests.</EmptyBlock>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {fleet.data?.map((ambulance) => (
            <AmbulanceCard key={ambulance.id} ambulance={ambulance} operators={operators.data ?? []} onChanged={reloadAll} />
          ))}
        </div>
      )}
      <section aria-labelledby="operators-heading" className="space-y-3">
        <h2 id="operators-heading" className="text-lg font-semibold text-slate-900">
          Operators
        </h2>
        {operators.loading && !operators.data ? (
          <LoadingBlock label="Loading operators…" />
        ) : operators.error && !operators.data ? (
          <ErrorBlock error={operators.error} onRetry={operators.reload} />
        ) : (
          operators.data && (
            <OperatorsTable
              operators={operators.data}
              onChanged={(rows) => {
                operators.setData(rows)
                fleet.reload()
              }}
            />
          )
        )}
      </section>
      {adding && (
        <AddAmbulanceDialog
          onClose={() => setAdding(false)}
          onCreated={() => {
            setAdding(false)
            fleet.reload()
          }}
        />
      )}
    </div>
  )
}
