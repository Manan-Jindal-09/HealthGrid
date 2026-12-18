import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import {
  FreshnessBadge,
  HospitalStatusBadge,
  ResourceVerificationBadge,
  SyntheticBadge,
} from '../../components/hospital/StatusBadges'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { Pagination } from '../../components/ui/Pagination'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { listHospitalQueue, listResourceQueue } from '../../services/verification.service'
import { HOSPITAL_TYPE_LABELS, type HospitalVerificationStatus } from '../../types/hospital'
import { RESOURCE_VERIFICATION_LABELS, type ResourceVerificationStatus } from '../../types/resource'
import { formatDateTime, timeAgo } from '../../utils/format'

const HOSPITAL_FILTERS: Record<string, { label: string; statuses: HospitalVerificationStatus[] }> = {
  open: { label: 'Open queue (pending, under review)', statuses: ['pending', 'under_review'] },
  changes_requested: { label: 'Changes requested', statuses: ['changes_requested'] },
  approved: { label: 'Approved', statuses: ['approved'] },
  rejected: { label: 'Rejected', statuses: ['rejected'] },
}

function HospitalQueue() {
  const [filter, setFilter] = useState('open')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const { data, error, loading, reload } = useAsyncData(
    () => listHospitalQueue({ status: HOSPITAL_FILTERS[filter].statuses, q: query.trim() || undefined, page }),
    [filter, query, page],
  )
  useLiveReload(reload, { types: ['hospital.verification_changed'] })
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField label="Show" value={filter} onChange={(e) => { setFilter(e.target.value); setPage(1) }}>
          {Object.entries(HOSPITAL_FILTERS).map(([value, { label }]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextField label="Search" type="search" value={query} onChange={(e) => { setQuery(e.target.value); setPage(1) }} placeholder="Name, city or registration number" />
      </div>
      {loading && !data ? (
        <LoadingBlock label="Loading hospitals…" />
      ) : error ? (
        <ErrorBlock error={error} onRetry={reload} />
      ) : !data || data.items.length === 0 ? (
        <EmptyBlock title="No hospitals here">Nothing is waiting in this list.</EmptyBlock>
      ) : (
        <>
          <Card className="overflow-hidden">
            <ul className="divide-y divide-slate-100">
              {data.items.map((hospital) => (
                <li key={hospital.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-semibold text-slate-900">{hospital.name}</h3>
                      <HospitalStatusBadge status={hospital.verification_status} />
                      {hospital.is_simulated && <SyntheticBadge />}
                    </div>
                    <p className="mt-0.5 text-sm text-slate-600">
                      {HOSPITAL_TYPE_LABELS[hospital.hospital_type]} · {hospital.city}, {hospital.state} · Reg.{' '}
                      {hospital.registration_number}
                    </p>
                    <p className="text-xs text-slate-500">Submitted {formatDateTime(hospital.submitted_at)}</p>
                  </div>
                  <Link
                    to={`/verification/hospitals/${hospital.id}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                    aria-label={`Review ${hospital.name}`}
                  >
                    Review <ArrowRight className="size-4" aria-hidden="true" />
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
          <Pagination page={data.page} pages={data.pages} total={data.total} onPage={setPage} label="hospitals" />
        </>
      )}
    </div>
  )
}

function ResourceQueue() {
  const [status, setStatus] = useState<ResourceVerificationStatus>('pending_verification')
  const [page, setPage] = useState(1)
  const { data, error, loading, reload } = useAsyncData(() => listResourceQueue({ status, page }), [status, page])
  useLiveReload(reload, { types: ['resource.verification_changed'] })
  return (
    <div className="space-y-4">
      <SelectField
        label="Show"
        value={status}
        onChange={(e) => { setStatus(e.target.value as ResourceVerificationStatus); setPage(1) }}
        className="max-w-xs"
      >
        {(['pending_verification', 'verified', 'disputed'] as const).map((value) => (
          <option key={value} value={value}>
            {RESOURCE_VERIFICATION_LABELS[value]}
          </option>
        ))}
      </SelectField>
      {loading && !data ? (
        <LoadingBlock label="Loading resources…" />
      ) : error ? (
        <ErrorBlock error={error} onRetry={reload} />
      ) : !data || data.items.length === 0 ? (
        <EmptyBlock title="No resources here">No resource is waiting in this list.</EmptyBlock>
      ) : (
        <>
          <Card className="overflow-hidden">
            <ul className="divide-y divide-slate-100">
              {data.items.map(({ resource, hospital_name, hospital_city }) => (
                <li key={resource.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-semibold text-slate-900">{resource.resource_name}</h3>
                      <ResourceVerificationBadge status={resource.verification_status} />
                      <FreshnessBadge status={resource.freshness_status} updatedAt={resource.last_updated_at} />
                    </div>
                    <p className="mt-0.5 text-sm text-slate-600">
                      {hospital_name}, {hospital_city} ·{' '}
                      {resource.tracking_mode === 'count'
                        ? `capacity ${resource.total_quantity} ${resource.unit}`
                        : 'facility status'}{' '}
                      · updated {timeAgo(resource.last_updated_at)}
                    </p>
                  </div>
                  <Link
                    to={`/verification/resources/${resource.id}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                    aria-label={`Review ${resource.resource_name} at ${hospital_name}`}
                  >
                    Review <ArrowRight className="size-4" aria-hidden="true" />
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
          <Pagination page={data.page} pages={data.pages} total={data.total} onPage={setPage} label="resources" />
        </>
      )}
    </div>
  )
}

/** Limited verification area for verification staff (not an admin console). */
export default function VerificationQueuePage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'resources' ? 'resources' : 'hospitals'
  const tabClass = (active: boolean) =>
    `rounded-lg px-4 py-2 text-sm font-semibold ${active ? 'bg-brand-700 text-white' : 'text-slate-700 hover:bg-slate-100'}`
  return (
    <div>
      <PageHeader
        title="Verification"
        description="Review hospital registrations and resource capacity. Decisions are recorded with your name; you cannot edit hospital data."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link
              to="/verification/duplicates"
              className="inline-flex items-center rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Possible duplicates
            </Link>
            <Link
              to="/verification/activity"
              className="inline-flex items-center rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Verification activity
            </Link>
          </div>
        }
      />
      <div role="tablist" aria-label="Verification queues" className="mb-5 inline-flex gap-1 rounded-xl border border-slate-200 bg-white p-1">
        <button type="button" role="tab" aria-selected={tab === 'hospitals'} className={tabClass(tab === 'hospitals')} onClick={() => setParams({})}>
          Hospitals
        </button>
        <button type="button" role="tab" aria-selected={tab === 'resources'} className={tabClass(tab === 'resources')} onClick={() => setParams({ tab: 'resources' })}>
          Resources
        </button>
      </div>
      <div role="tabpanel">{tab === 'hospitals' ? <HospitalQueue /> : <ResourceQueue />}</div>
    </div>
  )
}
