import { ArrowRight, Navigation, Phone, Siren } from 'lucide-react'
import { Link } from 'react-router'
import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS, type HospitalDiscoveryItem } from '../../types/hospital'
import { timeAgo } from '../../utils/format'
import { HospitalStatusBadge, SyntheticBadge } from '../hospital/StatusBadges'
import { Card } from '../ui/Card'
import { AvailabilitySummary } from './AvailabilitySummary'

export function HospitalCard({ hospital }: { hospital: HospitalDiscoveryItem }) {
  return (
    <Card className="flex flex-col p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="font-semibold text-slate-900">{hospital.name}</h3>
          <p className="text-xs text-slate-500">
            {HOSPITAL_TYPE_LABELS[hospital.hospital_type]} · {OWNERSHIP_LABELS[hospital.ownership_type]}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <HospitalStatusBadge status={hospital.verification_status} />
          {hospital.is_simulated && <SyntheticBadge />}
        </div>
      </div>
      <p className="mt-2 text-sm text-slate-600">
        {hospital.address_line}, {hospital.city}
      </p>
      <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-700">
        {hospital.distance_km !== null && (
          <span className="inline-flex items-center gap-1">
            <Navigation className="size-3.5" aria-hidden="true" />
            {hospital.distance_km} km away (straight line)
          </span>
        )}
        <span className="inline-flex items-center gap-1">
          <Siren className="size-3.5" aria-hidden="true" />
          {hospital.emergency_services_available ? 'Emergency services' : 'No emergency services listed'}
        </span>
        <span className="inline-flex items-center gap-1">
          <Phone className="size-3.5" aria-hidden="true" />
          {hospital.emergency_phone ?? hospital.phone}
        </span>
      </p>
      {hospital.departments.length > 0 && (
        <p className="mt-2 text-xs text-slate-600">
          <span className="font-semibold text-slate-700">Departments: </span>
          {hospital.departments.slice(0, 6).join(', ')}
          {hospital.departments.length > 6 && ` +${hospital.departments.length - 6} more`}
        </p>
      )}
      <p className="mt-1 text-xs text-slate-600">
        <span className="font-semibold text-slate-700">Specialists: </span>
        {hospital.specialist_count} listed, {hospital.on_duty_specialist_count} on duty
      </p>
      <div className="mt-3">
        <AvailabilitySummary summary={hospital.resource_summary} />
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
        <p className="text-xs text-slate-500">
          Resources updated {timeAgo(hospital.last_resource_update_at)} · hospital-reported
        </p>
        <Link
          to={`/patient/hospitals/${hospital.id}`}
          className="inline-flex items-center gap-1 text-sm font-semibold text-brand-700 hover:text-brand-800"
          aria-label={`View details of ${hospital.name}`}
        >
          Details <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
      </div>
    </Card>
  )
}
