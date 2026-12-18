import { ArrowRight, Building2, ClipboardList, Map, Siren, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { HospitalCard } from '../../components/patient/HospitalCard'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { RequestRow } from '../../components/patient/RequestRow'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useAuth } from '../../hooks/useAuth'
import { useLiveReload } from '../../hooks/useRealtime'
import { EMERGENCY_EVENTS } from '../../services/realtime/realtime.types'
import { nearbyHospitals } from '../../services/discovery.service'
import { listMyRequests } from '../../services/emergency.service'
import { getMyProfile } from '../../services/patients.service'
import { COMPLETION_LABELS } from '../../types/patient'

function QuickAction({ to, icon, label }: { to: string; icon: ReactNode; label: string }) {
  return (
    <Link
      to={to}
      className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-medium text-slate-800 shadow-sm hover:border-brand-200 hover:bg-brand-50"
    >
      <span className="text-brand-700">{icon}</span>
      {label}
    </Link>
  )
}

export default function PatientDashboardPage() {
  const { user } = useAuth()
  const { location } = usePatientLocation()
  const profile = useAsyncData(getMyProfile, [])
  const active = useAsyncData(() => listMyRequests({ group: 'active', page_size: 5 }), [])
  const recent = useAsyncData(() => listMyRequests({ group: 'closed', page_size: 3 }), [])
  // Status changes arrive on the patient's own channel (joined automatically).
  useLiveReload(active.reload, { types: EMERGENCY_EVENTS })
  useLiveReload(recent.reload, { types: EMERGENCY_EVENTS })
  const point = location ? approximate(location) : null
  const nearby = useAsyncData(
    () => (point ? nearbyHospitals(point.lat, point.lng, 25, 3) : Promise.resolve(null)),
    [point?.lat, point?.lng],
  )

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Hello, {user?.full_name}</h1>
          <p className="mt-1 text-sm text-slate-600">
            Find hospitals, check reported resource availability and track your emergency requests.
          </p>
        </div>
        <Link
          to="/patient/emergency/new"
          className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-red-700"
        >
          <Siren className="size-5" aria-hidden="true" />
          New emergency request
        </Link>
      </div>
      <EmergencyNotice />

      <section aria-label="Profile">
        {profile.loading && !profile.data ? (
          <LoadingBlock label="Loading your profile…" />
        ) : profile.error ? (
          <ErrorBlock error={profile.error} onRetry={profile.reload} />
        ) : profile.data && profile.data.completion.percent < 100 ? (
          <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
            <div>
              <p className="font-semibold text-slate-900">Profile {profile.data.completion.percent}% complete</p>
              <p className="text-sm text-slate-600">
                Missing: {profile.data.completion.missing.map((field) => COMPLETION_LABELS[field] ?? field).join(', ')}.
                These help a hospital reach you; medical details are always optional.
              </p>
              <div
                className="mt-2 h-2 w-56 overflow-hidden rounded-full bg-slate-100"
                role="progressbar"
                aria-label="Profile completion"
                aria-valuenow={profile.data.completion.percent}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <div className="h-full bg-brand-600" style={{ width: `${profile.data.completion.percent}%` }} />
              </div>
            </div>
            <Link to="/patient/profile" className="text-sm font-semibold text-brand-700 hover:text-brand-800">
              Complete profile
            </Link>
          </Card>
        ) : (
          profile.data && <p className="text-sm text-emerald-800">Your profile is complete.</p>
        )}
      </section>

      <section aria-label="Quick actions" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <QuickAction to="/patient/hospitals" icon={<Building2 className="size-5" aria-hidden="true" />} label="Find hospitals" />
        <QuickAction to="/patient/map" icon={<Map className="size-5" aria-hidden="true" />} label="Nearby hospitals" />
        <QuickAction to="/patient/requests" icon={<ClipboardList className="size-5" aria-hidden="true" />} label="My requests" />
        <QuickAction to="/patient/profile" icon={<UserRound className="size-5" aria-hidden="true" />} label="Edit profile" />
      </section>

      <section aria-labelledby="active-heading">
        <div className="flex items-center justify-between">
          <h2 id="active-heading" className="text-lg font-semibold text-slate-900">Active requests</h2>
          <Link to="/patient/requests" className="inline-flex items-center gap-1 text-sm font-medium text-brand-700">
            All requests <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
        </div>
        {active.loading && !active.data ? (
          <LoadingBlock />
        ) : active.error ? (
          <ErrorBlock error={active.error} onRetry={active.reload} />
        ) : !active.data || active.data.items.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">You have no active emergency requests.</p>
        ) : (
          <Card className="mt-3 px-5">
            <ul className="divide-y divide-slate-100">
              {active.data.items.map((request) => (
                <RequestRow key={request.id} request={request} />
              ))}
            </ul>
          </Card>
        )}
      </section>

      <section aria-labelledby="nearby-heading">
        <div className="flex items-center justify-between">
          <h2 id="nearby-heading" className="text-lg font-semibold text-slate-900">Nearby approved hospitals</h2>
          <Link to="/patient/hospitals" className="inline-flex items-center gap-1 text-sm font-medium text-brand-700">
            Search all <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
        </div>
        {!location ? (
          <p className="mt-2 text-sm text-slate-600">
            Set a location on the{' '}
            <Link to="/patient/hospitals" className="font-semibold text-brand-700">
              Find hospitals
            </Link>{' '}
            page or save a default location in your profile to see hospitals near you.
          </p>
        ) : nearby.loading && !nearby.data ? (
          <LoadingBlock label="Finding nearby hospitals…" />
        ) : nearby.error ? (
          <ErrorBlock error={nearby.error} onRetry={nearby.reload} />
        ) : !nearby.data || nearby.data.length === 0 ? (
          <EmptyBlock title="No approved hospitals within 25 km">Try the full search or the map.</EmptyBlock>
        ) : (
          <div className="mt-3 grid gap-4 lg:grid-cols-2">
            {nearby.data.map((hospital) => (
              <HospitalCard key={hospital.id} hospital={hospital} />
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="recent-heading">
        <h2 id="recent-heading" className="text-lg font-semibold text-slate-900">Recently closed requests</h2>
        {recent.data && recent.data.items.length > 0 ? (
          <Card className="mt-3 px-5">
            <ul className="divide-y divide-slate-100">
              {recent.data.items.map((request) => (
                <RequestRow key={request.id} request={request} />
              ))}
            </ul>
          </Card>
        ) : (
          <p className="mt-2 text-sm text-slate-600">{recent.loading ? 'Loading…' : 'No closed requests yet.'}</p>
        )}
      </section>
    </div>
  )
}
