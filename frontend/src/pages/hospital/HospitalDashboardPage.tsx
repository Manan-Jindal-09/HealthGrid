import { ArrowRight, BedDouble, CircleAlert, HeartPulse, History, Stethoscope, Users, Wind } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { HospitalStatusAlert } from '../../components/hospital/HospitalStatusAlert'
import {
  FreshnessBadge,
  HospitalStatusBadge,
  SyntheticBadge,
} from '../../components/hospital/StatusBadges'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { EMERGENCY_EVENTS, RESOURCE_EVENTS } from '../../services/realtime/realtime.types'
import { getMyHospital } from '../../services/hospitals.service'
import { getResourceSummary } from '../../services/resources.service'
import { listHospitalRequests } from '../../services/emergency.service'
import {
  CHANGE_TYPE_LABELS,
  type CategorySummary,
  type ResourceCategory,
} from '../../types/resource'
import { timeAgo } from '../../utils/format'

const KEY_CATEGORIES: { category: ResourceCategory; icon: ReactNode }[] = [
  { category: 'general_beds', icon: <BedDouble className="size-5" aria-hidden="true" /> },
  { category: 'icu_beds', icon: <HeartPulse className="size-5" aria-hidden="true" /> },
  { category: 'ventilators', icon: <Wind className="size-5" aria-hidden="true" /> },
]

function StatCard({ label, value, to, icon }: { label: string; value: number; to: string; icon: ReactNode }) {
  return (
    <Link to={to} className="group block">
      <Card className="flex items-center gap-4 p-5 transition-shadow group-hover:shadow-md">
        <span className="flex size-11 items-center justify-center rounded-xl bg-brand-50 text-brand-700">{icon}</span>
        <div>
          <p className="text-2xl font-bold text-slate-900">{value}</p>
          <p className="text-sm text-slate-600">{label}</p>
        </div>
      </Card>
    </Link>
  )
}

function AvailabilityCard({ summary, icon }: { summary: CategorySummary | undefined; icon: ReactNode }) {
  if (!summary) return null
  const reported = summary.resource_count > 0
  return (
    <Card className="p-5">
      <div className="flex items-center gap-2 text-slate-600">
        {icon}
        <h3 className="text-sm font-semibold">{summary.label}</h3>
      </div>
      {reported ? (
        <>
          <p className="mt-3 text-3xl font-bold text-slate-900">
            {summary.available_quantity}
            <span className="text-base font-medium text-slate-500"> / {summary.total_quantity}</span>
          </p>
          <p className="text-sm text-slate-600">available of total</p>
        </>
      ) : (
        <p className="mt-3 text-sm text-slate-500">Not reported yet</p>
      )}
    </Card>
  )
}

export default function HospitalDashboardPage() {
  const hospital = useAsyncData(getMyHospital, [])
  const summary = useAsyncData(getResourceSummary, [])
  const waiting = useAsyncData(() => listHospitalRequests({ status: 'pending_hospital_review' }), [])
  // Live updates: counts and summaries are re-read from the API (source of truth).
  useLiveReload(summary.reload, { types: RESOURCE_EVENTS })
  useLiveReload(waiting.reload, { types: EMERGENCY_EVENTS })
  useLiveReload(hospital.reload, { types: ['hospital.verification_changed'] })

  if ((hospital.loading && !hospital.data) || (summary.loading && !summary.data)) return <LoadingBlock label="Loading your hospital…" />
  if (hospital.error || !hospital.data)
    return hospital.error ? <ErrorBlock error={hospital.error} onRetry={hospital.reload} /> : null
  if (summary.error || !summary.data)
    return summary.error ? <ErrorBlock error={summary.error} onRetry={summary.reload} /> : null

  const h = hospital.data
  const s = summary.data
  const byCategory = new Map(s.categories.map((c) => [c.category, c]))

  return (
    <div className="space-y-8">
      <PageHeader
        title={h.name}
        badges={
          <>
            <HospitalStatusBadge status={h.verification_status} />
            {h.is_simulated && <SyntheticBadge />}
          </>
        }
        description={
          <>
            {h.city}, {h.state} · Last resource update: {timeAgo(s.last_resource_update_at)}
          </>
        }
      />

      <HospitalStatusAlert hospital={h} />

      {waiting.data && waiting.data.total > 0 && (
        <Link
          to="/hospital/requests"
          className="block rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-semibold text-red-900 hover:bg-red-100"
        >
          {waiting.data.total} emergency request{waiting.data.total === 1 ? '' : 's'} waiting for your review
        </Link>
      )}

      <section aria-label="Overview" className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Departments" value={h.department_count} to="/hospital/departments" icon={<Users className="size-5" aria-hidden="true" />} />
        <StatCard label="Specialists" value={h.specialist_count} to="/hospital/specialists" icon={<Stethoscope className="size-5" aria-hidden="true" />} />
        <StatCard label="Active resources" value={s.active_resource_count} to="/hospital/resources" icon={<BedDouble className="size-5" aria-hidden="true" />} />
      </section>

      <section aria-labelledby="availability-heading">
        <div className="flex items-center justify-between">
          <h2 id="availability-heading" className="text-lg font-semibold text-slate-900">
            Key availability
          </h2>
          <Link to="/hospital/resources" className="inline-flex items-center gap-1 text-sm font-medium text-brand-700 hover:text-brand-800">
            Update resources <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Hospital-reported values. Fresh = updated within {s.fresh_within_minutes} minutes; stale =
          older than {s.stale_after_minutes} minutes.
        </p>
        <div className="mt-3 grid gap-4 sm:grid-cols-3">
          {KEY_CATEGORIES.map(({ category, icon }) => (
            <AvailabilityCard key={category} summary={byCategory.get(category)} icon={icon} />
          ))}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="needs-update-heading">
          <Card className="h-full p-5">
            <h2 id="needs-update-heading" className="flex items-center gap-2 font-semibold text-slate-900">
              <CircleAlert className="size-4 text-amber-600" aria-hidden="true" />
              Needs an update
            </h2>
            {s.needs_update.length === 0 ? (
              <p className="mt-3 text-sm text-slate-600">
                {s.active_resource_count === 0
                  ? 'No resources yet. Add beds, ICU and equipment on the Resources page.'
                  : 'All resources were updated recently.'}
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-100">
                {s.needs_update.map((item) => (
                  <li key={item.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                    <span className="font-medium text-slate-800">{item.resource_name}</span>
                    <span className="flex items-center gap-2 text-slate-500">
                      {timeAgo(item.last_updated_at)}
                      <FreshnessBadge status={item.freshness_status} updatedAt={item.last_updated_at} />
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </section>

        <section aria-labelledby="recent-heading">
          <Card className="h-full p-5">
            <div className="flex items-center justify-between">
              <h2 id="recent-heading" className="flex items-center gap-2 font-semibold text-slate-900">
                <History className="size-4 text-brand-700" aria-hidden="true" />
                Recent resource changes
              </h2>
              <Link to="/hospital/resources/history" className="text-sm font-medium text-brand-700 hover:text-brand-800">
                View all
              </Link>
            </div>
            {s.recent_changes.length === 0 ? (
              <p className="mt-3 text-sm text-slate-600">No changes recorded yet.</p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-100">
                {s.recent_changes.map((change) => (
                  <li key={change.id} className="py-2 text-sm">
                    <p className="font-medium text-slate-800">
                      {change.resource_name}: {CHANGE_TYPE_LABELS[change.change_type]}
                    </p>
                    <p className="text-slate-500">
                      {change.previous_available !== null && `${change.previous_available} → `}
                      {change.new_available} available · {change.changed_by_name ?? 'System'} ·{' '}
                      {timeAgo(change.created_at)}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </section>
      </div>

      <section aria-label="Data quality" className="grid gap-4 sm:grid-cols-2">
        <Card className="p-5 text-sm">
          <h2 className="font-semibold text-slate-900">Data freshness</h2>
          <p className="mt-2 text-slate-600">
            {s.freshness_counts.fresh} fresh · {s.freshness_counts.aging} aging · {s.freshness_counts.stale} stale ·{' '}
            {s.freshness_counts.unknown} never reported
          </p>
        </Card>
        <Card className="p-5 text-sm">
          <h2 className="font-semibold text-slate-900">Verification</h2>
          <p className="mt-2 text-slate-600">
            {s.verification_counts.verified} verified · {s.verification_counts.pending_verification} pending ·{' '}
            {s.verification_counts.hospital_reported} hospital reported · {s.verification_counts.disputed} disputed
          </p>
        </Card>
      </section>
    </div>
  )
}
