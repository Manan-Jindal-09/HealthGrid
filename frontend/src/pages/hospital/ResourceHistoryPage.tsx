import { useState } from 'react'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { Pagination } from '../../components/ui/Pagination'
import { useAsyncData } from '../../hooks/useAsyncData'
import { getResourceHistory, listMyResources } from '../../services/resources.service'
import {
  CHANGE_TYPE_LABELS,
  OPERATIONAL_LABELS,
  type ResourceChangeType,
  type ResourceHistoryEntry,
} from '../../types/resource'
import { formatDateTime } from '../../utils/format'

function Change({ before, after }: { before: number | null; after: number }) {
  if (before === null || before === after) return <span>{after}</span>
  return (
    <span>
      <span className="text-slate-400 line-through">{before}</span> → <strong>{after}</strong>
    </span>
  )
}

function Values({ entry }: { entry: ResourceHistoryEntry }) {
  if (entry.new_operational_status) {
    return (
      <span>
        {entry.previous_operational_status && entry.previous_operational_status !== entry.new_operational_status
          ? `${OPERATIONAL_LABELS[entry.previous_operational_status]} → `
          : ''}
        <strong>{OPERATIONAL_LABELS[entry.new_operational_status]}</strong>
      </span>
    )
  }
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-2 text-xs">
      <dt className="text-slate-500">Available</dt>
      <dd>
        <Change before={entry.previous_available} after={entry.new_available} />
      </dd>
      <dt className="text-slate-500">Total</dt>
      <dd>
        <Change before={entry.previous_total} after={entry.new_total} />
      </dd>
      <dt className="text-slate-500">Occupied</dt>
      <dd>
        <Change before={entry.previous_occupied} after={entry.new_occupied} />
      </dd>
      <dt className="text-slate-500">Reserved</dt>
      <dd>
        <Change before={entry.previous_reserved} after={entry.new_reserved} />
      </dd>
      <dt className="text-slate-500">Out of service</dt>
      <dd>
        <Change before={entry.previous_out_of_service} after={entry.new_out_of_service} />
      </dd>
    </dl>
  )
}

export default function ResourceHistoryPage() {
  const [resourceId, setResourceId] = useState('')
  const [changeType, setChangeType] = useState<ResourceChangeType | ''>('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(1)
  const resources = useAsyncData(listMyResources, [])
  const history = useAsyncData(
    () =>
      getResourceHistory({
        resource_id: resourceId || undefined,
        change_type: changeType || undefined,
        from: from || undefined,
        to: to || undefined,
        page,
        page_size: 20,
      }),
    [resourceId, changeType, from, to, page],
  )
  const filtered = Boolean(resourceId || changeType || from || to)

  function filter<T>(setter: (value: T) => void) {
    return (value: T) => {
      setter(value)
      setPage(1)
    }
  }

  return (
    <div>
      <PageHeader
        title="Resource history"
        description="Every change to your resources: old and new values, who made it, when and why. History is permanent and cannot be edited or deleted."
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SelectField label="Resource" value={resourceId} onChange={(e) => filter(setResourceId)(e.target.value)}>
          <option value="">All resources</option>
          {(resources.data ?? []).map((resource) => (
            <option key={resource.id} value={resource.id}>
              {resource.resource_name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Change"
          value={changeType}
          onChange={(e) => filter(setChangeType)(e.target.value as ResourceChangeType | '')}
        >
          <option value="">All changes</option>
          {Object.entries(CHANGE_TYPE_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextField label="From" type="date" value={from} onChange={(e) => filter(setFrom)(e.target.value)} />
        <TextField label="To" type="date" value={to} onChange={(e) => filter(setTo)(e.target.value)} />
      </div>

      {history.loading && !history.data ? (
        <LoadingBlock label="Loading history…" />
      ) : history.error ? (
        <ErrorBlock error={history.error} onRetry={history.reload} />
      ) : !history.data || history.data.items.length === 0 ? (
        <EmptyBlock title={filtered ? 'No changes match these filters' : 'No changes recorded yet'} />
      ) : (
        <div className="space-y-4">
          <Card className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <caption className="sr-only">Resource change history</caption>
              <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3 font-semibold">When</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Resource</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Change</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Values</th>
                  <th scope="col" className="px-4 py-3 font-semibold">By</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 align-top">
                {history.data.items.map((entry) => (
                  <tr key={entry.id}>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-600">{formatDateTime(entry.created_at)}</td>
                    <td className="px-4 py-3 font-medium text-slate-900">{entry.resource_name}</td>
                    <td className="px-4 py-3 text-slate-700">
                      {CHANGE_TYPE_LABELS[entry.change_type]}
                      <span className="block text-xs text-slate-500">version {entry.resource_version}</span>
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      <Values entry={entry} />
                    </td>
                    <td className="px-4 py-3 text-slate-700">{entry.changed_by_name ?? '—'}</td>
                    <td className="px-4 py-3 text-slate-700">{entry.change_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Pagination
            page={history.data.page}
            pages={history.data.pages}
            total={history.data.total}
            onPage={setPage}
            label="changes"
          />
        </div>
      )}
    </div>
  )
}
