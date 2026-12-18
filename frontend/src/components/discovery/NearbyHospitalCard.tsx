import { ExternalLink, Navigation, Phone, Siren } from 'lucide-react'
import { Link } from 'react-router'
import type { NearbyHospital } from '../../types/discovery'
import { SOURCE_LABELS, hospitalDisplayName } from '../../types/discovery'
import { formatDateTime, timeAgo } from '../../utils/format'
import { SyntheticBadge } from '../hospital/StatusBadges'
import { AvailabilitySummary } from '../patient/AvailabilitySummary'
import { DataQualityBadge, DiscoveryStatusBadge, ResourcesUnknownBadge, UnknownNote } from './DiscoveryBadges'

const EMERGENCY_LABEL = {
  yes: 'Emergency services listed',
  no: 'No emergency department listed',
  unknown: 'Emergency services not recorded',
} as const

/** Card for one nearby hospital: a HealthGrid partner or a discovered (unregistered) one. */
export function NearbyHospitalCard({
  hospital,
  origin,
  showScore = false,
}: {
  hospital: NearbyHospital
  origin: { latitude: number; longitude: number } | null
  showScore?: boolean
}) {
  const isPartner = hospital.kind === 'partner'
  const detailPath = isPartner
    ? `/patient/hospitals/${hospital.partner_hospital_id}`
    : `/patient/discovered-hospitals/${hospital.id}`
  const external = hospital.sources.find((s) => s.source !== 'healthgrid')
  return (
    <article
      aria-label={hospitalDisplayName(hospital)}
      className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-sm"
    >
      <header className="space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h3 className="font-semibold text-slate-900">
            <Link to={detailPath} state={origin ? { origin } : undefined} className="hover:underline">
              {hospitalDisplayName(hospital)}
            </Link>
          </h3>
          {hospital.distance_km !== null && (
            <span className="text-slate-700">
              {hospital.distance_km} km <span className="text-xs text-slate-500">straight line</span>
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-1.5">
          <DiscoveryStatusBadge status={hospital.discovery_status} />
          {hospital.resources_known ? null : <ResourcesUnknownBadge />}
          {hospital.data_quality !== null && <DataQualityBadge value={hospital.data_quality} />}
          {hospital.is_simulated && <SyntheticBadge />}
        </div>
      </header>

      <dl className="grid gap-1 text-slate-700">
        <div>
          <dt className="sr-only">Address</dt>
          <dd>
            {[hospital.address, hospital.city, hospital.state, hospital.postcode].filter(Boolean).join(', ') ||
              'Address not recorded'}
          </dd>
        </div>
        <div className="flex items-center gap-1.5">
          <dt className="sr-only">Emergency services</dt>
          <Siren className="size-3.5 text-slate-500" aria-hidden="true" />
          <dd>{EMERGENCY_LABEL[hospital.emergency]}</dd>
        </div>
        {hospital.phone && (
          <div className="flex items-center gap-1.5">
            <dt className="sr-only">Phone</dt>
            <Phone className="size-3.5 text-slate-500" aria-hidden="true" />
            <dd>
              <a href={`tel:${hospital.phone}`} className="text-brand-700 hover:underline">
                {hospital.phone}
              </a>{' '}
              {!isPartner && <span className="text-xs text-slate-500">(as mapped, not checked)</span>}
            </dd>
          </div>
        )}
        {hospital.route && hospital.route.status === 'available' && (
          <div className="flex items-center gap-1.5">
            <dt className="sr-only">Road route</dt>
            <Navigation className="size-3.5 text-slate-500" aria-hidden="true" />
            <dd>
              {hospital.route.road_distance_km} km by road, about {Math.round(hospital.route.eta_minutes ?? 0)} min
              (no live traffic)
            </dd>
          </div>
        )}
        {hospital.route && hospital.route.status === 'unavailable' && (
          <div className="text-xs text-slate-500">
            <dt className="sr-only">Road route</dt>
            <dd>No road route found; travel time unknown.</dd>
          </div>
        )}
      </dl>

      {isPartner ? (
        <div className="space-y-1">
          <p className="text-xs font-semibold text-slate-700">Hospital-reported availability</p>
          <AvailabilitySummary summary={hospital.resource_summary} />
        </div>
      ) : (
        <UnknownNote />
      )}

      {hospital.possible_duplicate_of && (
        <p className="text-xs text-amber-800">
          May be the same hospital as HealthGrid partner “{hospital.possible_duplicate_of}” (under review).
        </p>
      )}

      {showScore && hospital.suitability && (
        <details className="text-xs text-slate-600">
          <summary className="cursor-pointer font-semibold text-slate-700">
            Suitability {hospital.suitability.score} / 100 (distance and listed emergency services only)
          </summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {hospital.suitability.explanation.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </details>
      )}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2 text-xs text-slate-500">
        <span>
          {isPartner
            ? hospital.last_updated_at
              ? `Resources updated ${timeAgo(hospital.last_updated_at)}`
              : 'No resource update yet'
            : `${SOURCE_LABELS[external?.source ?? ''] ?? 'External source'} · Last external data refresh: ${formatDateTime(hospital.last_updated_at)}`}
        </span>
        {external?.url && (
          <a href={external.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-brand-700 hover:underline">
            Source record <ExternalLink className="size-3" aria-hidden="true" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        )}
      </footer>
    </article>
  )
}
