import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { RequestRow } from '../../components/patient/RequestRow'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { Pagination } from '../../components/ui/Pagination'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { EMERGENCY_EVENTS } from '../../services/realtime/realtime.types'
import { listMyRequests } from '../../services/emergency.service'
import { STATUS_LABELS, type EmergencyStatus } from '../../types/emergency'

type Group = 'active' | 'closed' | 'all'
const GROUPS: { value: Group; label: string }[] = [
  { value: 'active', label: 'Active' },
  { value: 'closed', label: 'Closed' },
  { value: 'all', label: 'All' },
]

export default function MyRequestsPage() {
  const [group, setGroup] = useState<Group>('active')
  const [status, setStatus] = useState<EmergencyStatus | ''>('')
  const [page, setPage] = useState(1)
  const requests = useAsyncData(
    () => listMyRequests({ group, status: status || undefined, page, page_size: 10 }),
    [group, status, page],
  )
  useLiveReload(requests.reload, { types: EMERGENCY_EVENTS })
  return (
    <div className="space-y-5">
      <PageHeader
        title="My requests"
        description="Every emergency request you submitted, with its current status."
        actions={
          <Link
            to="/patient/emergency/new"
            className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700"
          >
            <Plus className="size-4" aria-hidden="true" />
            New request
          </Link>
        }
      />
      <div className="flex flex-wrap items-end gap-4">
        <div role="tablist" aria-label="Request groups" className="inline-flex gap-1 rounded-xl border border-slate-200 bg-white p-1">
          {GROUPS.map((item) => (
            <button
              key={item.value}
              type="button"
              role="tab"
              aria-selected={group === item.value}
              onClick={() => {
                setGroup(item.value)
                setStatus('')
                setPage(1)
              }}
              className={`rounded-lg px-4 py-2 text-sm font-semibold ${
                group === item.value ? 'bg-brand-700 text-white' : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <label className="text-sm text-slate-700">
          <span className="mr-2">Status</span>
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as EmergencyStatus | '')
              setPage(1)
            }}
            className="rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm"
          >
            <option value="">Any</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {requests.loading && !requests.data ? (
        <LoadingBlock label="Loading requests…" />
      ) : requests.error ? (
        <ErrorBlock error={requests.error} onRetry={requests.reload} />
      ) : !requests.data || requests.data.items.length === 0 ? (
        <EmptyBlock title="No requests here">
          {group === 'active' ? 'You have no open emergency requests.' : 'Nothing to show for this filter.'}
        </EmptyBlock>
      ) : (
        <div className="space-y-4">
          <Card className="px-5">
            <ul className="divide-y divide-slate-100">
              {requests.data.items.map((request) => (
                <RequestRow key={request.id} request={request} />
              ))}
            </ul>
          </Card>
          <Pagination
            page={requests.data.page}
            pages={requests.data.pages}
            total={requests.data.total}
            onPage={setPage}
            label="requests"
          />
        </div>
      )}
    </div>
  )
}
