import { useState } from 'react'
import { Checkbox } from '../../components/form/Checkbox'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import { HospitalCard } from '../../components/patient/HospitalCard'
import { LocationPicker } from '../../components/patient/LocationPicker'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { Pagination } from '../../components/ui/Pagination'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload, useRealtimeChannels } from '../../hooks/useRealtime'
import { eventHospitalId } from '../../services/realtime/realtime.events'
import { RESOURCE_EVENTS, channels } from '../../services/realtime/realtime.types'
import { searchHospitals } from '../../services/discovery.service'
import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS, type HospitalType, type OwnershipType } from '../../types/hospital'
import { CATEGORY_LABELS, type ResourceCategory } from '../../types/resource'

/** Search approved hospitals with server-side filtering and pagination. */
export default function HospitalDiscoveryPage() {
  const { location } = usePatientLocation()
  const [q, setQ] = useState('')
  const [hospitalType, setHospitalType] = useState<HospitalType | ''>('')
  const [ownership, setOwnership] = useState<OwnershipType | ''>('')
  const [department, setDepartment] = useState('')
  const [specialization, setSpecialization] = useState('')
  const [category, setCategory] = useState<ResourceCategory | ''>('')
  const [emergency, setEmergency] = useState(false)
  const [verified, setVerified] = useState(false)
  const [page, setPage] = useState(1)
  const point = location ? approximate(location) : null

  const results = useAsyncData(
    () =>
      searchHospitals({
        q: q.trim() || undefined,
        hospital_type: hospitalType || undefined,
        ownership_type: ownership || undefined,
        department: department.trim() || undefined,
        specialization: specialization.trim() || undefined,
        resource_category: category || undefined,
        emergency_services: emergency || undefined,
        verified_resources: verified || undefined,
        lat: point?.lat,
        lng: point?.lng,
        page,
        page_size: 10,
      }),
    [q, hospitalType, ownership, department, specialization, category, emergency, verified, point?.lat, point?.lng, page],
  )

  // Live availability for the hospitals on this page only (one channel each).
  const visibleIds = (results.data?.items ?? []).map((hospital) => hospital.id)
  useRealtimeChannels(visibleIds.map(channels.publicHospital))
  useLiveReload(results.reload, {
    types: RESOURCE_EVENTS,
    match: (event) => visibleIds.includes(eventHospitalId(event) ?? ''),
    debounceMs: 1000,
  })

  function filter<T>(setter: (value: T) => void) {
    return (value: T) => {
      setter(value)
      setPage(1)
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Find hospitals"
        description="Only hospitals approved by HealthGrid staff are listed. Availability is reported by each hospital; check its freshness and verification labels."
      />
      <LocationPicker onChange={() => setPage(1)} />

      <section aria-label="Search filters" className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-3">
        <TextField label="Hospital name or city" type="search" value={q} onChange={(e) => filter(setQ)(e.target.value)} />
        <TextField label="Department" type="search" value={department} onChange={(e) => filter(setDepartment)(e.target.value)} placeholder="e.g. Cardiology" />
        <TextField label="Specialist or specialization" type="search" value={specialization} onChange={(e) => filter(setSpecialization)(e.target.value)} />
        <SelectField label="Hospital type" value={hospitalType} onChange={(e) => filter(setHospitalType)(e.target.value as HospitalType | '')}>
          <option value="">Any type</option>
          {Object.entries(HOSPITAL_TYPE_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Government / private" value={ownership} onChange={(e) => filter(setOwnership)(e.target.value as OwnershipType | '')}>
          <option value="">Any ownership</option>
          {Object.entries(OWNERSHIP_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Has availability in"
          value={category}
          onChange={(e) => filter(setCategory)(e.target.value as ResourceCategory | '')}
        >
          <option value="">Any resource</option>
          {Object.entries(CATEGORY_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <Checkbox label="Emergency services only" checked={emergency} onChange={(e) => filter(setEmergency)(e.target.checked)} />
        <Checkbox
          label="Has staff-verified resources"
          checked={verified}
          onChange={(e) => filter(setVerified)(e.target.checked)}
        />
      </section>

      {results.loading && !results.data ? (
        <LoadingBlock label="Searching hospitals…" />
      ) : results.error ? (
        <ErrorBlock error={results.error} onRetry={results.reload} />
      ) : !results.data || results.data.items.length === 0 ? (
        <EmptyBlock title="No approved hospitals match">Try fewer filters or a different search.</EmptyBlock>
      ) : (
        <div className="space-y-4" aria-busy={results.loading}>
          <p className="text-sm text-slate-600">
            {location ? 'Nearest first. Distances are straight-line, not travel time.' : 'Sorted by name. Set a location to sort by distance.'}
          </p>
          <div className="grid gap-4 lg:grid-cols-2">
            {results.data.items.map((hospital) => (
              <HospitalCard key={hospital.id} hospital={hospital} />
            ))}
          </div>
          <Pagination page={results.data.page} pages={results.data.pages} total={results.data.total} onPage={setPage} label="hospitals" />
        </div>
      )}
    </div>
  )
}
