import { useState } from 'react'
import { HospitalCard } from '../../components/patient/HospitalCard'
import { HospitalMap } from '../../components/patient/HospitalMap'
import { LocationPicker } from '../../components/patient/LocationPicker'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { eventHospitalId } from '../../services/realtime/realtime.events'
import { RESOURCE_EVENTS, channels } from '../../services/realtime/realtime.types'
import { searchHospitals } from '../../services/discovery.service'

const MAP_RADIUS_KM = 50

/**
 * Approved hospitals on an OpenStreetMap map. With a location: hospitals within 50 km;
 * without: the first 100 hospitals. The data never includes the patient's coordinates.
 */
export default function HospitalMapPage() {
  const { location } = usePatientLocation()
  const point = location ? approximate(location) : null
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const results = useAsyncData(
    () =>
      searchHospitals(
        point
          ? { lat: point.lat, lng: point.lng, radius_km: MAP_RADIUS_KM, page_size: 100 }
          : { page_size: 100 },
      ),
    [point?.lat, point?.lng],
  )
  const hospitals = results.data?.items ?? []
  const selected = hospitals.find((hospital) => hospital.id === selectedId) ?? null
  // Up to 100 markers: listen to the public feed and keep only visible hospitals.
  useLiveReload(results.reload, {
    types: RESOURCE_EVENTS,
    channel: channels.publicResources,
    match: (event) => hospitals.some((hospital) => hospital.id === eventHospitalId(event)),
    debounceMs: 2000,
  })

  return (
    <div className="space-y-5">
      <PageHeader
        title="Hospital map"
        description={
          location
            ? `Approved hospitals within ${MAP_RADIUS_KM} km of your location.`
            : 'Approved hospitals. Set a location to centre the map on you and sort by distance.'
        }
      />
      <LocationPicker onChange={() => setSelectedId(null)} />
      {results.loading && !results.data ? (
        <LoadingBlock label="Loading hospitals…" />
      ) : results.error ? (
        <ErrorBlock error={results.error} onRetry={results.reload} />
      ) : hospitals.length === 0 ? (
        <EmptyBlock title="No approved hospitals in this area" />
      ) : (
        <div className="grid gap-5 lg:grid-cols-[1fr_22rem]">
          <HospitalMap hospitals={hospitals} patient={location} selectedId={selectedId} onSelect={setSelectedId} />
          <div className="space-y-3">
            {selected ? (
              <HospitalCard hospital={selected} />
            ) : (
              <p className="text-sm text-slate-600">Select a marker, or a hospital below, to see its details.</p>
            )}
            <ul aria-label="Hospitals on the map" className="max-h-80 space-y-1 overflow-y-auto">
              {hospitals.map((hospital) => (
                <li key={hospital.id}>
                  <button
                    type="button"
                    aria-pressed={hospital.id === selectedId}
                    onClick={() => setSelectedId(hospital.id)}
                    className={`w-full rounded-lg px-3 py-2 text-left text-sm ${
                      hospital.id === selectedId ? 'bg-brand-50 font-semibold text-brand-800' : 'hover:bg-slate-100'
                    }`}
                  >
                    {hospital.name}
                    {hospital.distance_km !== null && <span className="text-slate-500"> · {hospital.distance_km} km</span>}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  )
}
