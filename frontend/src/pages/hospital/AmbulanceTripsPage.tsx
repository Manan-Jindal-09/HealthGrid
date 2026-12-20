import { useState } from 'react'
import { AssignmentList } from '../../components/ambulance/AssignmentList'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { listHospitalTrips } from '../../services/ambulance.service'
import { ASSIGNMENT_EVENTS } from '../../services/realtime/realtime.types'

type Filter = 'active' | 'closed' | 'all'

export default function AmbulanceTripsPage() {
  const [filter, setFilter] = useState<Filter>('active')
  const { data, error, loading, reload } = useAsyncData(
    () => listHospitalTrips(filter === 'all' ? undefined : filter === 'active'),
    [filter],
  )
  useLiveReload(reload, { types: ASSIGNMENT_EVENTS })
  return (
    <div>
      <PageHeader title="Ambulance trips" description="Trips dispatched by your hospital." />
      <div role="group" aria-label="Filter trips" className="mb-4 flex gap-2">
        {(['active', 'closed', 'all'] as Filter[]).map((value) => (
          <button
            key={value}
            type="button"
            aria-pressed={filter === value}
            onClick={() => setFilter(value)}
            className={`rounded-full px-3 py-1.5 text-sm font-medium ${
              filter === value ? 'bg-brand-700 text-white' : 'bg-white text-slate-700 ring-1 ring-slate-300'
            }`}
          >
            {value === 'active' ? 'Active' : value === 'closed' ? 'Closed' : 'All'}
          </button>
        ))}
      </div>
      {loading && !data ? (
        <LoadingBlock label="Loading trips…" />
      ) : error && !data ? (
        <ErrorBlock error={error} onRetry={reload} />
      ) : data && data.length === 0 ? (
        <EmptyBlock title={filter === 'active' ? 'No active trips' : 'No trips'}>
          Dispatch an ambulance from an accepted emergency request.
        </EmptyBlock>
      ) : (
        data && <AssignmentList items={data} linkTo={(id) => `/hospital/ambulances/assignments/${id}`} />
      )}
    </div>
  )
}
