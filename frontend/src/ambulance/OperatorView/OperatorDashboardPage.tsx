import { Ambulance, Building2, MapPin, PauseCircle, PlayCircle } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { AssignmentList } from '../../components/ambulance/AssignmentList'
import { AmbulanceStatusBadge, OperatorStatusBadge } from '../../components/ambulance/AmbulanceBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { toApiError } from '../../services/api'
import { getOperatorProfile, listOperatorAssignments, setDuty } from '../../services/ambulance.service'
import { ASSIGNMENT_EVENTS } from '../../services/realtime/realtime.types'
import { AMBULANCE_TYPE_LABELS, CAPABILITY_LABELS } from '../../types/ambulance'

export default function OperatorDashboardPage() {
  const profile = useAsyncData(getOperatorProfile, [])
  const trips = useAsyncData(listOperatorAssignments, [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useLiveReload(
    () => {
      profile.reload()
      trips.reload()
    },
    { types: [...ASSIGNMENT_EVENTS, 'ambulance.updated'] },
  )

  if (profile.loading && !profile.data) return <LoadingBlock label="Loading your profile…" />
  if (profile.error && !profile.data) return <ErrorBlock error={profile.error} onRetry={profile.reload} />
  if (!profile.data) return null
  const me = profile.data
  const active = trips.data?.filter((t) => t.is_active) ?? []
  const onDuty = me.status === 'available'
  const busyWithTrip = me.status === 'assigned' || me.status === 'on_trip'

  const toggle = async () => {
    setBusy(true)
    setError(null)
    try {
      profile.setData(await setDuty(!onDuty))
    } catch (caught) {
      setError(toApiError(caught).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={`Hello, ${me.full_name}`}
        description="Ambulance operator view. Assignments come only from your hospital's dispatchers."
        badges={<OperatorStatusBadge status={me.status} />}
      />
      {me.status === 'suspended' && (
        <Alert tone="error" title="You are suspended from assignments">
          {me.suspended_reason ?? 'Contact your hospital.'}
        </Alert>
      )}
      {error && <Alert tone="error">{error}</Alert>}

      {active.length > 0 && (
        <section aria-labelledby="active-heading" className="space-y-2">
          <h2 id="active-heading" className="font-semibold text-slate-900">
            Active assignment
          </h2>
          <AssignmentList items={active} linkTo={(id) => `/operator/assignments/${id}`} />
        </section>
      )}

      <div className="grid gap-5 md:grid-cols-2">
        <Card className="space-y-3 p-5">
          <h2 className="flex items-center gap-2 font-semibold text-slate-900">
            <Building2 className="size-4 text-brand-700" aria-hidden="true" />
            Duty status
          </h2>
          {me.hospital ? (
            <p className="text-sm text-slate-600">Fleet: {me.hospital.name}</p>
          ) : (
            <Alert tone="info">
              You are not attached to a hospital fleet yet. Your hospital or HealthGrid staff can add you.
            </Alert>
          )}
          {me.status !== 'suspended' && me.hospital && !busyWithTrip && (
            <Button
              variant={onDuty ? 'secondary' : 'primary'}
              onClick={() => void toggle()}
              loading={busy}
              className="min-h-11"
            >
              {onDuty ? <PauseCircle className="size-4" aria-hidden="true" /> : <PlayCircle className="size-4" aria-hidden="true" />}
              {onDuty ? 'Go off duty' : 'Go on duty'}
            </Button>
          )}
          {busyWithTrip && <p className="text-xs text-slate-500">Finish your active trip before changing duty status.</p>}
          <p className="flex gap-1.5 text-xs text-slate-500">
            <MapPin className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            Your location is never shared while on duty without a trip. You start sharing on an accepted assignment.
          </p>
        </Card>
        <Card className="space-y-3 p-5">
          <h2 className="flex items-center gap-2 font-semibold text-slate-900">
            <Ambulance className="size-4 text-brand-700" aria-hidden="true" />
            Your ambulance
          </h2>
          {me.ambulance ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{me.ambulance.ambulance_number}</span>
                <AmbulanceStatusBadge status={me.ambulance.status} />
              </div>
              <p className="text-sm text-slate-600">{AMBULANCE_TYPE_LABELS[me.ambulance.ambulance_type]}</p>
              <p className="text-xs text-slate-500">
                Recorded equipment:{' '}
                {me.ambulance.capabilities.map((c) => CAPABILITY_LABELS[c]).join(', ') || 'none recorded'}
              </p>
            </>
          ) : (
            <p className="text-sm text-slate-600">No ambulance assigned to you. Your hospital sets the crew.</p>
          )}
        </Card>
      </div>

      {trips.data && active.length === 0 && (
        <EmptyBlock
          title="No active assignment"
          action={
            <Link to="/operator/assignments" className="text-sm font-medium text-brand-700 hover:underline">
              See past assignments
            </Link>
          }
        >
          {onDuty ? 'New assignments appear here as soon as your hospital dispatches you.' : 'Go on duty to receive assignments.'}
        </EmptyBlock>
      )}
    </div>
  )
}
