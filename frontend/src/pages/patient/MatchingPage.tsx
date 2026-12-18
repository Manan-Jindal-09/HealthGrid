import { ArrowLeft, RefreshCw, Search, Sparkles } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { Checkbox } from '../../components/form/Checkbox'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { RecommendationCard } from '../../components/patient/RecommendationCard'
import { RecommendationComparison } from '../../components/patient/RecommendationComparison'
import { RecommendationMap } from '../../components/patient/RecommendationMap'
import { RequestStatusBadge } from '../../components/patient/RequestBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useRealtime, useRealtimeChannels, useRealtimeEvents } from '../../hooks/useRealtime'
import { toApiError, type ApiError } from '../../services/api'
import { getMyRequest, selectHospitalForRequest } from '../../services/emergency.service'
import { getLatestRecommendation, runMatching } from '../../services/matching.service'
import { eventHospitalId } from '../../services/realtime/realtime.events'
import { RESOURCE_EVENTS, channels } from '../../services/realtime/realtime.types'
import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS, type HospitalType, type OwnershipType } from '../../types/hospital'
import type { MatchingRequest, MatchingResult, Recommendation } from '../../types/matching'
import { formatDateTime, timeAgo } from '../../utils/format'

const MAX_COMPARE = 3
const RADIUS_OPTIONS = [10, 25, 50, 100, 200]
// Specific equipment a patient may add (the backend also accepts aliases such as "CT scan").
const EXTRA_RESOURCES: { value: string; label: string }[] = [
  { value: 'ct_scanner', label: 'CT scanner' },
  { value: 'mri_scanner', label: 'MRI scanner' },
  { value: 'x_ray', label: 'X-ray' },
  { value: 'ultrasound', label: 'Ultrasound' },
  { value: 'ventilator', label: 'Ventilator' },
  { value: 'nicu_bed', label: 'Neonatal ICU bed' },
  { value: 'isolation_bed', label: 'Isolation bed' },
  { value: 'trauma_care', label: 'Trauma care' },
  { value: 'cath_lab', label: 'Cardiac catheterisation lab' },
  { value: 'blood_bank', label: 'Blood bank' },
]

interface Filters {
  radius: number
  ownership: OwnershipType | ''
  hospitalType: HospitalType | ''
  department: string
  specialization: string
  extraResource: string
  emergencyOnly: boolean
}

const DEFAULT_FILTERS: Filters = {
  radius: 50,
  ownership: '',
  hospitalType: '',
  department: '',
  specialization: '',
  extraResource: '',
  emergencyOnly: false,
}

function toPayload(requestId: string, filters: Filters): MatchingRequest {
  return {
    emergency_request_id: requestId,
    max_radius_km: filters.radius,
    ownership_types: filters.ownership ? [filters.ownership] : [],
    hospital_types: filters.hospitalType ? [filters.hospitalType] : [],
    department: filters.department.trim() || undefined,
    specialization: filters.specialization.trim() || undefined,
    resource_types: filters.extraResource ? [filters.extraResource] : [],
    emergency_services_only: filters.emergencyOnly,
  }
}

function fromCriteria(result: MatchingResult): Filters {
  const typed = result.criteria.requirements.find((r) => r.source === 'criteria')
  return {
    radius: result.criteria.radius_km,
    ownership: result.criteria.ownership_types[0] ?? '',
    hospitalType: result.criteria.hospital_types[0] ?? '',
    department: result.criteria.department ?? '',
    specialization: result.criteria.specialization ?? '',
    extraResource: typed?.resource_types[0] ?? '',
    emergencyOnly: result.criteria.emergency_services_only,
  }
}

export default function MatchingPage() {
  const { requestId = '' } = useParams()
  const navigate = useNavigate()
  const request = useAsyncData(() => getMyRequest(requestId), [requestId])
  const latest = useAsyncData(() => getLatestRecommendation(requestId), [requestId])
  const [result, setResult] = useState<MatchingResult | null>(null)
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS)
  const [running, setRunning] = useState(false)
  const [runError, setRunError] = useState<ApiError | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const [outdated, setOutdated] = useState<string | null>(null)
  const [sending, setSending] = useState<Recommendation | null>(null)
  const [sendBusy, setSendBusy] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)

  const shown = result ?? latest.data ?? null
  const all = shown ? [...shown.results, ...shown.provisional_results] : []
  // Watched: listed hospitals, plus excluded ones (a change there can make them suitable).
  const watched = new Map<string, string>([
    ...all.map((r): [string, string] => [r.hospital.id, r.hospital.name]),
    ...(shown?.excluded_hospitals ?? []).map((h): [string, string] => [h.hospital_id, h.name]),
  ])
  const ids = [...watched.keys()]

  // Restore the filters of a previously stored run once (state adjusted during render).
  const [restoredFrom, setRestoredFrom] = useState<string | null>(null)
  if (latest.data && !result && restoredFrom !== latest.data.recommendation_id) {
    setRestoredFrom(latest.data.recommendation_id)
    setFilters(fromCriteria(latest.data))
  }

  // Live: a resource change at a listed hospital makes this snapshot potentially outdated.
  // Recommendations are NOT re-run automatically; the patient decides when to refresh.
  useRealtimeChannels(ids.map(channels.publicHospital))
  useRealtimeEvents(RESOURCE_EVENTS, (event) => {
    const hospitalId = eventHospitalId(event)
    const name = hospitalId ? watched.get(hospitalId) : undefined
    if (name) setOutdated(`Availability at ${name} changed after these recommendations were generated.`)
  })
  const { client } = useRealtime()
  useEffect(() => {
    if (!client || !shown) return
    return client.onResync(() =>
      setOutdated('The live connection was interrupted; availability may have changed since these recommendations.'),
    )
  }, [client, shown])

  async function run(event?: FormEvent) {
    event?.preventDefault()
    setRunning(true)
    setRunError(null)
    try {
      const next = await runMatching(toPayload(requestId, filters))
      setResult(next)
      setOutdated(null)
      setCompareIds([])
      setSelectedId(next.results[0]?.hospital.id ?? next.provisional_results[0]?.hospital.id ?? null)
    } catch (caught) {
      setRunError(toApiError(caught))
    } finally {
      setRunning(false)
    }
  }

  async function send() {
    if (!sending) return
    setSendBusy(true)
    setSendError(null)
    try {
      await selectHospitalForRequest(requestId, sending.hospital.id)
      navigate(`/patient/requests/${requestId}`, { state: { sentTo: sending.hospital.name } })
    } catch (caught) {
      setSendError(toApiError(caught).message)
      setSendBusy(false)
    }
  }

  if ((request.loading && !request.data) || (latest.loading && !latest.data && !result))
    return <LoadingBlock label="Loading recommendations…" />
  if (request.error && !request.data) return <ErrorBlock error={request.error} onRetry={request.reload} />
  if (!request.data) return null

  const req = request.data
  const open = req.is_active
  const selectable = req.status === 'submitted' && Boolean(shown?.selectable)
  const compared = all.filter((r) => compareIds.includes(r.hospital.id))
  const set = <K extends keyof Filters>(key: K, value: Filters[K]) => setFilters((f) => ({ ...f, [key]: value }))

  return (
    <div className="space-y-5">
      <Link
        to={`/patient/requests/${requestId}`}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Request {req.request_number}
      </Link>
      <PageHeader
        title="Suitable hospitals"
        badges={<RequestStatusBadge status={req.status} />}
        description="Ranked from the hospitals' reported data for your request. You choose where to send it."
      />
      <EmergencyNotice compact />

      {!open && (
        <Alert tone="info" title="This request is closed">
          New recommendations are available only for open requests.
        </Alert>
      )}
      {open && req.status !== 'submitted' && (
        <Alert tone="info" title="Already sent to a hospital">
          This request was sent to {req.hospital?.name ?? 'a hospital'} and is waiting for its answer. The list below is for
          information only.
        </Alert>
      )}

      {open && (
        <Card className="p-4">
          <form onSubmit={run} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Matching options">
            <SelectField label="Maximum distance" value={filters.radius} onChange={(e) => set('radius', Number(e.target.value))}>
              {RADIUS_OPTIONS.map((km) => (
                <option key={km} value={km}>
                  {km} km
                </option>
              ))}
            </SelectField>
            <SelectField
              label="Ownership"
              value={filters.ownership}
              onChange={(e) => set('ownership', e.target.value as OwnershipType | '')}
            >
              <option value="">Any</option>
              {Object.entries(OWNERSHIP_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </SelectField>
            <SelectField
              label="Hospital type"
              value={filters.hospitalType}
              onChange={(e) => set('hospitalType', e.target.value as HospitalType | '')}
            >
              <option value="">Any</option>
              {Object.entries(HOSPITAL_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </SelectField>
            <SelectField
              label="Also needs (optional)"
              value={filters.extraResource}
              onChange={(e) => set('extraResource', e.target.value)}
            >
              <option value="">Nothing else</option>
              {EXTRA_RESOURCES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </SelectField>
            <TextField
              label="Department (optional)"
              value={filters.department}
              maxLength={80}
              onChange={(e) => set('department', e.target.value)}
              placeholder="e.g. Cardiology"
            />
            <TextField
              label="Specialist (optional)"
              value={filters.specialization}
              maxLength={80}
              onChange={(e) => set('specialization', e.target.value)}
              placeholder="e.g. Cardiologist"
            />
            <div className="flex items-end">
              <Checkbox
                label="Only hospitals listing emergency services"
                checked={filters.emergencyOnly}
                onChange={(e) => set('emergencyOnly', e.target.checked)}
              />
            </div>
            <div className="flex items-end">
              <Button type="submit" loading={running} loadingText="Finding hospitals…" className="w-full">
                {shown ? <RefreshCw className="size-4" aria-hidden="true" /> : <Search className="size-4" aria-hidden="true" />}
                {shown ? 'Refresh recommendations' : 'Find suitable hospitals'}
              </Button>
            </div>
          </form>
          <p className="mt-3 text-xs text-slate-500">
            Required resources come from your request ({req.required_resources.length ? 'as you selected them' : 'its type'}).
            Filters narrow the list; they never relax the backend&apos;s eligibility rules.
          </p>
        </Card>
      )}

      {runError && <Alert tone="error">{runError.message}</Alert>}
      {latest.error && !shown && <Alert tone="warning">Could not load earlier recommendations: {latest.error.message}</Alert>}

      {outdated && shown && (
        <Alert tone="warning" title="Recommendations may be outdated">
          {outdated}{' '}
          {open && (
            <button type="button" onClick={() => void run()} className="font-semibold underline">
              Refresh recommendations
            </button>
          )}
        </Alert>
      )}

      {!shown ? (
        <EmptyBlock title="No recommendations yet">
          <Sparkles className="mx-auto mb-1 size-4 text-slate-400" aria-hidden="true" />
          {open
            ? 'Choose any options above and select “Find suitable hospitals”.'
            : 'No recommendations were generated for this request.'}
        </EmptyBlock>
      ) : (
        <>
          <p className="text-sm text-slate-600" aria-live="polite">
            Generated {timeAgo(shown.generated_at)} ({formatDateTime(shown.generated_at)}) · algorithm v
            {shown.config_version ?? shown.algorithm_version} · {shown.eligible_count} confirmed, {shown.provisional_count} unconfirmed,{' '}
            {shown.excluded_count} not suitable of {shown.candidates_considered} hospitals within{' '}
            {shown.criteria.radius_km} km. Availability may have changed since.
          </p>

          {all.length > 0 && (
            <RecommendationMap
              origin={{ latitude: req.latitude, longitude: req.longitude }}
              recommendations={all}
              selectedId={selectedId}
              onSelect={setSelectedId}
            />
          )}

          {compared.length >= 2 && <RecommendationComparison items={compared} onClear={() => setCompareIds([])} />}

          <section aria-labelledby="confirmed-heading" className="space-y-3">
            <h2 id="confirmed-heading" className="text-lg font-semibold text-slate-900">
              Recommended hospitals
            </h2>
            {shown.results.length === 0 ? (
              <Alert tone="info" title="No confirmed match">
                No hospital within {shown.criteria.radius_km} km currently reports everything this request needs with
                recent data. Try a larger distance, check the unconfirmed list below, or contact hospitals directly.
              </Alert>
            ) : (
              shown.results.map((r) => (
                <RecommendationCard
                  key={r.hospital.id}
                  recommendation={r}
                  selected={selectedId === r.hospital.id}
                  compared={compareIds.includes(r.hospital.id)}
                  canCompare={compareIds.length < MAX_COMPARE}
                  selectable={selectable}
                  onFocus={() => setSelectedId(r.hospital.id)}
                  onToggleCompare={() =>
                    setCompareIds((list) =>
                      list.includes(r.hospital.id) ? list.filter((id) => id !== r.hospital.id) : [...list, r.hospital.id],
                    )
                  }
                  onSend={() => setSending(r)}
                />
              ))
            )}
          </section>

          {shown.provisional_results.length > 0 && (
            <section aria-labelledby="provisional-heading" className="space-y-3">
              <h2 id="provisional-heading" className="text-lg font-semibold text-slate-900">
                Unconfirmed availability
              </h2>
              <p className="text-sm text-slate-600">
                These hospitals list what you need, but the data is stale, never reported or disputed. Call them to
                confirm before going.
              </p>
              {shown.provisional_results.map((r) => (
                <RecommendationCard
                  key={r.hospital.id}
                  recommendation={r}
                  selected={selectedId === r.hospital.id}
                  compared={compareIds.includes(r.hospital.id)}
                  canCompare={compareIds.length < MAX_COMPARE}
                  selectable={selectable}
                  onFocus={() => setSelectedId(r.hospital.id)}
                  onToggleCompare={() =>
                    setCompareIds((list) =>
                      list.includes(r.hospital.id) ? list.filter((id) => id !== r.hospital.id) : [...list, r.hospital.id],
                    )
                  }
                  onSend={() => setSending(r)}
                />
              ))}
            </section>
          )}

          {shown.excluded_hospitals.length > 0 && (
            <details className="rounded-2xl border border-slate-200 bg-white p-4">
              <summary className="cursor-pointer font-medium text-slate-800">
                Not suitable for this request ({shown.excluded_count})
              </summary>
              <ul className="mt-3 space-y-2 text-sm">
                {shown.excluded_hospitals.map((h) => (
                  <li key={h.hospital_id}>
                    <span className="font-medium text-slate-900">{h.name}</span>
                    <span className="text-slate-500">
                      {' '}
                      · {h.city}
                      {h.distance_km !== null && ` · ${h.distance_km} km`}
                    </span>
                    <ul className="list-disc pl-5 text-slate-600">
                      {h.reasons.map((reason) => (
                        <li key={reason}>{reason}</li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ul>
            </details>
          )}

          {(shown.nearby_not_on_healthgrid?.length ?? 0) > 0 && (
            <section aria-labelledby="unregistered-heading" className="space-y-2 rounded-2xl border border-slate-200 bg-white p-4">
              <h2 id="unregistered-heading" className="font-semibold text-slate-900">
                Nearby hospitals not on HealthGrid ({shown.nearby_not_on_healthgrid?.length})
              </h2>
              <p className="text-sm text-slate-600">
                Found in OpenStreetMap. They are not scored: their bed and equipment availability is unknown, and
                HealthGrid cannot send them your request. Call them or emergency services directly.
              </p>
              <ul className="space-y-1 text-sm">
                {shown.nearby_not_on_healthgrid?.map((h) => (
                  <li key={h.discovered_id}>
                    <Link to={`/patient/discovered-hospitals/${h.discovered_id}`} className="font-medium text-brand-700 hover:underline">
                      {h.name ?? 'Name not recorded in the source'}
                    </Link>
                    <span className="text-slate-500">
                      {h.distance_km !== null && ` · ${h.distance_km} km`}
                      {h.emergency === 'yes' ? ' · emergency services listed' : h.emergency === 'no' ? ' · no emergency department listed' : ''}
                      {h.is_simulated && ' · synthetic'}
                    </span>
                  </li>
                ))}
              </ul>
              {shown.discovery && <p className="text-xs text-slate-500">{shown.discovery.attribution}</p>}
            </section>
          )}

          <Card className="p-4">
            <h2 className="text-sm font-semibold text-slate-900">Limitations</h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-600">
              {shown.limitations.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </Card>
        </>
      )}

      {sending && (
        <ConfirmDialog
          title={`Send request to ${sending.hospital.name}?`}
          confirmLabel="Send request"
          busy={sendBusy}
          error={sendError}
          onConfirm={() => void send()}
          onCancel={() => {
            setSending(null)
            setSendError(null)
          }}
        >
          <p>
            {sending.hospital.name} will see your request and decide whether it can help. Sending is not an acceptance:
            wait for the hospital&apos;s answer, and call emergency services if your condition is life-threatening.
          </p>
          {sending.eligibility_status === 'provisional' && (
            <p className="font-medium text-amber-900">This hospital&apos;s availability is not confirmed.</p>
          )}
        </ConfirmDialog>
      )}
    </div>
  )
}
