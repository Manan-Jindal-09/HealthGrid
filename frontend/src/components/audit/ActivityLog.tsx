import { CheckCircle2, XCircle } from 'lucide-react'
import { useState } from 'react'
import { useAsyncData } from '../../hooks/useAsyncData'
import { listAuditLogs } from '../../services/audit.service'
import { AUDIT_ACTION_LABELS, type AuditEntry } from '../../types/audit'
import { formatDateTime } from '../../utils/format'
import { SelectField } from '../form/SelectField'
import { TextField } from '../form/TextField'
import { Badge } from '../ui/Badge'
import { Card } from '../ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../ui/DataStates'
import { Pagination } from '../ui/Pagination'

/** Readable "key: value" pairs of the safe audit metadata (ids, statuses, counts). */
function Details({ details }: { details: Record<string, unknown> }) {
  const entries = Object.entries(details)
  if (entries.length === 0) return <span className="text-slate-400">—</span>
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-brand-700">Show details</summary>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5">
        {entries.map(([key, value]) => (
          <div key={key} className="contents">
            <dt className="text-slate-500">{key.replaceAll('_', ' ')}</dt>
            <dd className="break-all text-slate-700">
              {typeof value === 'object' && value !== null ? JSON.stringify(value) : String(value)}
            </dd>
          </div>
        ))}
      </dl>
    </details>
  )
}

function Outcome({ entry }: { entry: AuditEntry }) {
  return entry.outcome === 'success' ? (
    <Badge tone="success" icon={CheckCircle2} label="Done" context="Outcome" />
  ) : (
    <Badge tone="danger" icon={XCircle} label="Failed" context="Outcome" />
  )
}

/**
 * Read-only audit list (Stage 9). The server decides which events the viewer may see;
 * this component only filters and pages. There is no edit or delete: audit records are
 * append-only.
 */
export function ActivityLog({ actions }: { actions: string[] }) {
  const [action, setAction] = useState('')
  const [requestId, setRequestId] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(1)
  const log = useAsyncData(
    () =>
      listAuditLogs({
        action: action || undefined,
        request_id: requestId.trim() || undefined,
        date_from: from || undefined,
        date_to: to || undefined,
        page,
        page_size: 25,
      }),
    [action, requestId, from, to, page],
  )
  const filtered = Boolean(action || requestId || from || to)

  function filter(setter: (value: string) => void) {
    return (value: string) => {
      setter(value)
      setPage(1)
    }
  }

  return (
    <div>
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SelectField label="Action" value={action} onChange={(e) => filter(setAction)(e.target.value)}>
          <option value="">All actions</option>
          {actions.map((value) => (
            <option key={value} value={value}>
              {AUDIT_ACTION_LABELS[value] ?? value}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Request ID"
          value={requestId}
          maxLength={64}
          onChange={(e) => filter(setRequestId)(e.target.value)}
        />
        <TextField label="From" type="date" value={from} onChange={(e) => filter(setFrom)(e.target.value)} />
        <TextField label="To" type="date" value={to} onChange={(e) => filter(setTo)(e.target.value)} />
      </div>

      {log.loading && !log.data ? (
        <LoadingBlock label="Loading activity…" />
      ) : log.error ? (
        <ErrorBlock error={log.error} onRetry={log.reload} />
      ) : !log.data || log.data.items.length === 0 ? (
        <EmptyBlock title={filtered ? 'No activity matches these filters' : 'No activity recorded yet'} />
      ) : (
        <div className="space-y-4">
          <Card className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <caption className="sr-only">Activity log</caption>
              <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3 font-semibold">When</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Action</th>
                  <th scope="col" className="px-4 py-3 font-semibold">By</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Resource</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Request ID</th>
                  <th scope="col" className="px-4 py-3 font-semibold">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 align-top">
                {log.data.items.map((entry) => (
                  <tr key={entry.id}>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-600">{formatDateTime(entry.created_at)}</td>
                    <td className="px-4 py-3">
                      <span className="font-medium text-slate-900">
                        {AUDIT_ACTION_LABELS[entry.action] ?? entry.action}
                      </span>
                      <span className="mt-0.5 block text-xs text-slate-600">{entry.description}</span>
                      <span className="mt-1 block">
                        <Outcome entry={entry} />
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-700">{entry.actor_label}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {entry.resource_type.replaceAll('_', ' ')}
                      {entry.resource_id && <span className="block break-all font-mono">{entry.resource_id}</span>}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-600">{entry.request_id ?? '—'}</td>
                    <td className="px-4 py-3">
                      <Details details={entry.details} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Pagination
            page={log.data.page}
            pages={log.data.pages}
            total={log.data.total}
            onPage={setPage}
            label="events"
          />
        </div>
      )}
    </div>
  )
}
