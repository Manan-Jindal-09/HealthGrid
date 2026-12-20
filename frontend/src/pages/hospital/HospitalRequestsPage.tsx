import { ArrowRight, BellRing, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { SelectField } from '../../components/form/SelectField'
import { PriorityBadge, RequestStatusBadge } from '../../components/patient/RequestBadges'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { Pagination } from '../../components/ui/Pagination'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePolling } from '../../hooks/usePolling'
import { useIsLive, useLiveReload, useRealtimeEvents } from '../../hooks/useRealtime'
import type { EmergencyEventData } from '../../services/realtime/realtime.types'
import { EMERGENCY_EVENTS } from '../../services/realtime/realtime.types'
import { listHospitalRequests } from '../../services/emergency.service'
import { REQUEST_TYPE_LABELS, STATUS_LABELS, type EmergencyStatus } from '../../types/emergency'
import { CATEGORY_LABELS } from '../../types/resource'
import { formatDateTime } from '../../utils/format'

const STATUSES: EmergencyStatus[] = [
  'pending_hospital_review',
  'accepted',
  'declined',
  'completed',
  'cancelled',
  'expired',
]

export default function HospitalRequestsPage() {
  const [status, setStatus] = useState<EmergencyStatus | ''>('')
  const [page, setPage] = useState(1)
  const requests = useAsyncData(
    () => listHospitalRequests({ status: status || undefined, page }),
    [status, page],
  )
  // New and changed requests arrive on the hospital's channel; the list is re-read.
  const [arrived, setArrived] = useState<string[]>([])
  useLiveReload(requests.reload, { types: EMERGENCY_EVENTS })
  useRealtimeEvents(['emergency_request.created', 'emergency_request.status_changed'], (event) => {
    const data = event.data as unknown as EmergencyEventData
    // Only the request number: never medical details in notices.
    if (data.status === 'pending_hospital_review' && !arrived.includes(data.request_number)) {
      setArrived((current) => [...current, data.request_number])
    }
  })
  const live = useIsLive()
  usePolling(requests.reload, 30000, !live) // fallback while live updates are unavailable

  return (
    <div className="space-y-5">
      <PageHeader
        title="Emergency requests"
        description="Requests patients sent to your hospital. Waiting requests come first, then by patient-reported urgency (not a clinical triage)."
        actions={
          <Button variant="secondary" onClick={requests.reload} loading={requests.loading} loadingText="Refreshing…">
            <RefreshCw className="size-4" aria-hidden="true" />
            Refresh
          </Button>
        }
      />
      {arrived.length > 0 && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50 px-4 py-3 text-sm text-brand-900"
        >
          <span className="inline-flex items-center gap-2">
            <BellRing className="size-4" aria-hidden="true" />
            {arrived.length === 1
              ? `New request ${arrived[0]} is waiting for your review.`
              : `${arrived.length} new requests are waiting for your review.`}
          </span>
          <button type="button" className="font-medium underline underline-offset-2" onClick={() => setArrived([])}>
            Dismiss
          </button>
        </div>
      )}
      <SelectField
        label="Status"
        value={status}
        onChange={(e) => {
          setStatus(e.target.value as EmergencyStatus | '')
          setPage(1)
        }}
        className="max-w-xs"
      >
        <option value="">All statuses</option>
        {STATUSES.map((value) => (
          <option key={value} value={value}>
            {STATUS_LABELS[value]}
          </option>
        ))}
      </SelectField>
      {requests.loading && !requests.data ? (
        <LoadingBlock label="Loading requests…" />
      ) : requests.error ? (
        <ErrorBlock error={requests.error} onRetry={requests.reload} />
      ) : !requests.data || requests.data.items.length === 0 ? (
        <EmptyBlock title="No emergency requests">Requests sent to your hospital appear here.</EmptyBlock>
      ) : (
        <div className="space-y-4">
          <Card className="overflow-hidden">
            <ul className="divide-y divide-slate-100">
              {requests.data.items.map((request) => (
                <li key={request.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-semibold text-slate-900">{request.request_number}</h2>
                      <RequestStatusBadge status={request.status} />
                      <PriorityBadge priority={request.priority} />
                    </div>
                    <p className="mt-0.5 text-sm text-slate-600">
                      {REQUEST_TYPE_LABELS[request.request_type]} · {request.patient_name} · {request.distance_km} km away
                    </p>
                    <p className="text-xs text-slate-500">
                      {request.required_resources.length > 0 &&
                        `Needs: ${request.required_resources.map((r) => CATEGORY_LABELS[r]).join(', ')} · `}
                      Received {formatDateTime(request.created_at)}
                    </p>
                  </div>
                  <Link
                    to={`/hospital/requests/${request.id}`}
                    aria-label={`Open request ${request.request_number}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Open <ArrowRight className="size-4" aria-hidden="true" />
                  </Link>
                </li>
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
