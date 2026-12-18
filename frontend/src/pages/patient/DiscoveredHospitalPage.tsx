import { ArrowLeft, ExternalLink, Globe, Navigation, Phone, Siren } from 'lucide-react'
import { Link, Navigate, useParams } from 'react-router'
import { DataQualityBadge, DiscoveryStatusBadge, ResourcesUnknownBadge, UnknownNote } from '../../components/discovery/DiscoveryBadges'
import { NearbyHospitalMap } from '../../components/discovery/NearbyHospitalMap'
import { SyntheticBadge } from '../../components/hospital/StatusBadges'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { getDiscoveredHospital } from '../../services/discovery.service'
import { SOURCE_LABELS, hospitalDisplayName } from '../../types/discovery'
import { formatDateTime } from '../../utils/format'

const EMERGENCY_LABEL = {
  yes: 'Emergency services listed in the map data',
  no: 'Listed as having no emergency department',
  unknown: 'Not recorded',
} as const

/**
 * A hospital found in public map data (OpenStreetMap). Shows only what the source says,
 * with the source named. Unknown fields stay "not recorded". No HealthGrid operational
 * features (requests, resources): the hospital is not a HealthGrid partner.
 */
export default function DiscoveredHospitalPage() {
  const { recordId = '' } = useParams()
  const { location } = usePatientLocation()
  const point = location ? approximate(location) : null
  const detail = useAsyncData(
    () => getDiscoveredHospital(recordId, point ? { latitude: point.lat, longitude: point.lng } : undefined),
    [recordId, point?.lat, point?.lng],
  )

  if (detail.loading && !detail.data) return <LoadingBlock label="Loading hospital…" />
  if (detail.error) return <ErrorBlock error={detail.error} onRetry={detail.reload} />
  const hospital = detail.data
  if (!hospital) return null
  // Linked to an approved HealthGrid partner: the partner profile is the one listing.
  if (hospital.discovery_status === 'verified_partner' && hospital.partner_hospital_id) {
    return <Navigate to={`/patient/hospitals/${hospital.partner_hospital_id}`} replace />
  }
  const source = hospital.sources[0]
  const unknown = <span className="text-slate-500">Not recorded</span>
  return (
    <div className="space-y-5">
      <Link to="/patient/map" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" /> Back to nearby hospitals
      </Link>
      <PageHeader
        title={hospitalDisplayName(hospital)}
        description={SOURCE_LABELS[source?.source ?? ''] ?? 'External source'}
        badges={
          <>
            <DiscoveryStatusBadge status={hospital.discovery_status} />
            <ResourcesUnknownBadge />
            {hospital.data_quality !== null && <DataQualityBadge value={hospital.data_quality} />}
            {hospital.is_simulated && <SyntheticBadge />}
          </>
        }
      />
      <EmergencyNotice />
      {hospital.discovery_status === 'disputed' && (
        <p role="status" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-800">
          HealthGrid verification staff marked this record as disputed (for example, closed or not a hospital).
          Confirm before travelling.
        </p>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="space-y-3 p-5 text-sm">
          <h2 className="font-semibold text-slate-900">Public information</h2>
          <dl className="grid grid-cols-[9rem_1fr] gap-x-3 gap-y-2">
            <dt className="text-slate-500">Address</dt>
            <dd>{[hospital.address, hospital.city, hospital.state, hospital.postcode, hospital.country].filter(Boolean).join(', ') || unknown}</dd>
            <dt className="text-slate-500">
              <Siren className="mr-1 inline size-3.5" aria-hidden="true" />
              Emergency
            </dt>
            <dd>{EMERGENCY_LABEL[hospital.emergency]}</dd>
            <dt className="text-slate-500">
              <Phone className="mr-1 inline size-3.5" aria-hidden="true" />
              Phone
            </dt>
            <dd>
              {hospital.phone ? (
                <>
                  <a className="text-brand-700 hover:underline" href={`tel:${hospital.phone}`}>
                    {hospital.phone}
                  </a>{' '}
                  <span className="text-xs text-slate-500">(as mapped, not checked by HealthGrid)</span>
                </>
              ) : (
                unknown
              )}
            </dd>
            <dt className="text-slate-500">
              <Globe className="mr-1 inline size-3.5" aria-hidden="true" />
              Website
            </dt>
            <dd>
              {hospital.website ? (
                <a className="text-brand-700 hover:underline" href={hospital.website} target="_blank" rel="noreferrer noopener">
                  {hospital.website}
                  <span className="sr-only"> (opens in a new tab)</span>
                </a>
              ) : (
                unknown
              )}
            </dd>
            <dt className="text-slate-500">Operator type</dt>
            <dd>{hospital.operator_type ?? unknown}</dd>
            <dt className="text-slate-500">Listed specialities</dt>
            <dd>{hospital.specialties.length ? `${hospital.specialties.join(', ')} (as listed, not verified)` : unknown}</dd>
          </dl>
        </Card>

        <Card className="space-y-3 p-5 text-sm">
          <h2 className="font-semibold text-slate-900">Distance and route</h2>
          {hospital.distance_km === null ? (
            <p className="text-slate-600">Set a location on the nearby hospitals page to see the distance.</p>
          ) : (
            <p>{hospital.distance_km} km in a straight line from your search point.</p>
          )}
          {hospital.route?.status === 'available' ? (
            <p className="flex items-center gap-1.5">
              <Navigation className="size-4 text-slate-500" aria-hidden="true" />
              {hospital.route.road_distance_km} km by road, about {Math.round(hospital.route.eta_minutes ?? 0)} min. Road-network
              estimate without live traffic.
            </p>
          ) : (
            <p className="text-slate-600">Road distance and travel time are not available.</p>
          )}
          <NearbyHospitalMap
            hospitals={[hospital]}
            origin={point ? { latitude: point.lat, longitude: point.lng } : { latitude: hospital.latitude, longitude: hospital.longitude }}
            radiusKm={10}
            selectedId={hospital.id}
            onSelect={() => {}}
          />
        </Card>
      </div>

      <Card className="space-y-2 p-5 text-sm">
        <h2 className="font-semibold text-slate-900">Resources and requests</h2>
        <UnknownNote />
        <p className="text-slate-600">
          This hospital is not a HealthGrid partner, so HealthGrid cannot send it an emergency request or show its
          availability.
          {hospital.discovery_status === 'registered_pending_verification' &&
            ' It has registered with HealthGrid and is waiting for verification.'}
        </p>
      </Card>

      <Card className="space-y-2 p-5 text-xs text-slate-600">
        <h2 className="text-sm font-semibold text-slate-900">Source</h2>
        <p>
          {SOURCE_LABELS[source?.source ?? ''] ?? 'External source'}
          {source?.external_id && ` · ${source.external_id}`}
        </p>
        <p>Last external data refresh: {formatDateTime(hospital.last_updated_at)}</p>
        {hospital.source_updated_at && <p>Record last edited in the source: {formatDateTime(hospital.source_updated_at)}</p>}
        {source?.url && (
          <a className="inline-flex items-center gap-1 text-brand-700 hover:underline" href={source.url} target="_blank" rel="noreferrer noopener">
            View the source record <ExternalLink className="size-3" aria-hidden="true" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        )}
        <p>{hospital.attribution}</p>
      </Card>
    </div>
  )
}
