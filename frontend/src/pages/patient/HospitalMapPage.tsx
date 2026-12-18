import { Search } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ProviderBanner } from '../../components/discovery/DiscoveryBadges'
import { NearbyHospitalCard } from '../../components/discovery/NearbyHospitalCard'
import { NearbyHospitalMap } from '../../components/discovery/NearbyHospitalMap'
import { Checkbox } from '../../components/form/Checkbox'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import { LocationPicker } from '../../components/patient/LocationPicker'
import { Button } from '../../components/ui/Button'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useGeolocation } from '../../hooks/useGeolocation'
import { useLiveReload } from '../../hooks/useRealtime'
import { discoverNearby } from '../../services/discovery.service'
import { eventHospitalId } from '../../services/realtime/realtime.events'
import { RESOURCE_EVENTS, channels } from '../../services/realtime/realtime.types'
import {
  DEFAULT_DISCOVERY_RADIUS,
  DISCOVERY_RADII,
  hospitalDisplayName,
  type DiscoverySort,
  type FacilityFilter,
  type NearbyResponse,
} from '../../types/discovery'

/**
 * Nearby hospitals (Part 10): HealthGrid verified partners AND hospitals found in
 * OpenStreetMap that never registered. On opening, the browser is asked for the location
 * once (unless permission was already denied); manual coordinates and a click on the map
 * work too. Coordinates are rounded to about 100 m before they leave the browser.
 */
export default function HospitalMapPage() {
  const { location, setLocation } = usePatientLocation()
  const geo = useGeolocation()
  const requestLocation = geo.request
  const asked = useRef(false)
  const [permissionDenied, setPermissionDenied] = useState(false)
  const [radius, setRadius] = useState<number>(DEFAULT_DISCOVERY_RADIUS)
  const [sort, setSort] = useState<DiscoverySort>('distance')
  const [facility, setFacility] = useState<FacilityFilter | ''>('')
  const [emergencyOnly, setEmergencyOnly] = useState(false)
  const [nameInput, setNameInput] = useState('')
  const [name, setName] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)

  // Ask for the device location once when the page opens, unless already known or denied.
  useEffect(() => {
    if (location || asked.current) return
    asked.current = true
    const ask = () => requestLocation((position) => setLocation({ ...position, source: 'device' }))
    const permissions = navigator.permissions
    if (permissions?.query) {
      permissions
        .query({ name: 'geolocation' as PermissionName })
        .then((result) => {
          if (result.state === 'denied') setPermissionDenied(true)
          else ask()
        })
        .catch(ask)
    } else {
      ask()
    }
  }, [location, requestLocation, setLocation])

  const point = location ? approximate(location) : null
  const results = useAsyncData<NearbyResponse | null>(
    () =>
      point
        ? discoverNearby({
            latitude: point.lat,
            longitude: point.lng,
            radius_km: radius,
            q: name || undefined,
            facility_type: facility || undefined,
            emergency_only: emergencyOnly || undefined,
            sort,
          })
        : Promise.resolve(null),
    [point?.lat, point?.lng, radius, name, facility, emergencyOnly, sort],
  )
  const data = results.data
  const hospitals = data?.items ?? []

  // The server refreshes external data in the background; ask again until it is done
  // (every 5 s, at most 2 minutes for one search).
  const polls = useRef(0)
  const reload = results.reload
  const refreshing = data?.provider.status === 'refreshing'
  useEffect(() => {
    polls.current = 0
  }, [point?.lat, point?.lng, radius])
  useEffect(() => {
    if (!refreshing || polls.current >= 24) return
    const timer = window.setTimeout(() => {
      polls.current += 1
      reload()
    }, 5000)
    return () => window.clearTimeout(timer)
  }, [refreshing, data, reload])
  const origin = point ? { latitude: point.lat, longitude: point.lng } : null

  useLiveReload(results.reload, {
    types: RESOURCE_EVENTS,
    channel: channels.publicResources,
    match: (event) => hospitals.some((h) => h.kind === 'partner' && h.partner_hospital_id === eventHospitalId(event)),
    debounceMs: 2000,
  })

  function applyName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setName(nameInput.trim())
  }

  const partners = data?.counts.verified_partner ?? 0
  const others = (data?.total ?? 0) - partners

  return (
    <div className="space-y-5">
      <PageHeader
        title="Nearby hospitals"
        description="Hospitals near you, whether or not they are on HealthGrid. Only HealthGrid verified partners report bed and equipment availability; for the others it is unknown."
      />
      <LocationPicker onChange={() => setSelectedId(null)} />
      {!location && geo.status === 'requesting' && <LoadingBlock label="Asking your browser for your location…" />}
      {!location && (geo.status === 'denied' || permissionDenied) && (
        <p role="status" className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
          Location permission was denied. Enter a location manually, or click a point on the map.
        </p>
      )}

      <form onSubmit={applyName} className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-4 lg:items-end">
        <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-4 [&>div]:flex-1">
          <TextField
            label="Hospital name"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            placeholder="e.g. District Hospital"
            maxLength={100}
          />
          <Button type="submit" variant="secondary" aria-label="Search by name">
            <Search className="size-4" aria-hidden="true" />
          </Button>
        </div>
        <SelectField label="Radius" value={radius} onChange={(e) => setRadius(Number(e.target.value))}>
          {DISCOVERY_RADII.map((r) => (
            <option key={r} value={r}>
              {r} km
            </option>
          ))}
        </SelectField>
        <SelectField label="Facility" value={facility} onChange={(e) => setFacility(e.target.value as FacilityFilter | '')}>
          <option value="">All</option>
          <option value="hospital">Hospitals</option>
          <option value="clinic">Clinics (HealthGrid partners)</option>
        </SelectField>
        <SelectField label="Sort by" value={sort} onChange={(e) => setSort(e.target.value as DiscoverySort)}>
          <option value="distance">Distance</option>
          <option value="suitability">Suitability (distance + emergency services)</option>
        </SelectField>
        <Checkbox label="Emergency services listed" checked={emergencyOnly} onChange={(e) => setEmergencyOnly(e.target.checked)} />
      </form>

      {!origin ? (
        <div className="space-y-3">
          <EmptyBlock title="Choose a location to find hospitals">
            Use your current location, enter coordinates, or click a point on the map.
          </EmptyBlock>
          <NearbyHospitalMap
            hospitals={[]}
            origin={null}
            radiusKm={radius}
            selectedId={null}
            onSelect={setSelectedId}
            onPick={(latitude, longitude) => setLocation({ latitude, longitude, source: 'manual' })}
          />
        </div>
      ) : results.loading && !data ? (
        <LoadingBlock label="Finding hospitals near you…" />
      ) : results.error ? (
        <ErrorBlock error={results.error} onRetry={results.reload} />
      ) : data ? (
        <div className="space-y-4">
          <ProviderBanner provider={data.provider} />
          <p className="text-sm text-slate-700" role="status">
            {data.total} hospital{data.total === 1 ? '' : 's'} within {data.radius_km} km: {partners} HealthGrid verified
            partner{partners === 1 ? '' : 's'}, {others} other{others === 1 ? '' : 's'}.
            {data.total > hospitals.length && ` Showing ${hospitals.length}: every HealthGrid partner and the nearest others.`}
            {!data.routing_enabled && ' Distances are straight lines; travel time is not available.'}
          </p>
          <div className="grid gap-5 lg:grid-cols-[1fr_24rem]">
            <NearbyHospitalMap
              hospitals={hospitals}
              origin={origin}
              radiusKm={data.radius_km}
              selectedId={selectedId}
              onSelect={setSelectedId}
              onPick={(latitude, longitude) => {
                setSelectedId(null)
                setLocation({ latitude, longitude, source: 'manual' })
              }}
            />
            <div className="space-y-3">
              {hospitals.length === 0 && refreshing ? (
                <LoadingBlock label="Looking for hospitals near you in public map data…" />
              ) : hospitals.length === 0 ? (
                <EmptyBlock title={`No hospitals found within ${data.radius_km} km`}>
                  {data.radius_km < 50
                    ? 'Try a larger radius or another location.'
                    : 'Try another location. The map data may not cover this area well.'}
                </EmptyBlock>
              ) : (
                <ul aria-label="Hospitals near you" className="max-h-[32rem] space-y-1 overflow-y-auto">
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
                        {hospitalDisplayName(hospital)}
                        <span className="text-slate-500">
                          {' '}
                          · {hospital.distance_km} km · {hospital.kind === 'partner' ? 'partner' : 'not on HealthGrid'}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
          {hospitals.length > 0 && (
            <section aria-label="Hospital details" className="grid gap-3 md:grid-cols-2">
              {(selectedId ? hospitals.filter((h) => h.id === selectedId) : hospitals.slice(0, 6)).map((hospital) => (
                <NearbyHospitalCard key={hospital.id} hospital={hospital} origin={origin} showScore={sort === 'suitability'} />
              ))}
            </section>
          )}
        </div>
      ) : null}
    </div>
  )
}
