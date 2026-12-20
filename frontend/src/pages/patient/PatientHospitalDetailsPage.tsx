import { ArrowLeft, Clock, Globe, Navigation, Phone, ShieldCheck, Siren } from 'lucide-react'
import { Link, useParams } from 'react-router'
import {
  FreshnessBadge,
  HospitalStatusBadge,
  OperationalBadge,
  ResourceVerificationBadge,
  SpecialistAvailabilityBadge,
  SyntheticBadge,
} from '../../components/hospital/StatusBadges'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { Card } from '../../components/ui/Card'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { eventHospitalId } from '../../services/realtime/realtime.events'
import { RESOURCE_EVENTS, channels } from '../../services/realtime/realtime.types'
import {
  getPublicDepartments,
  getPublicHospital,
  getPublicResources,
  getPublicSpecialists,
} from '../../services/discovery.service'
import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS } from '../../types/hospital'
import { CATEGORY_LABELS, type ResourceCategory, type ResourcePublic } from '../../types/resource'
import { formatDateTime, formatFee, timeAgo } from '../../utils/format'

function ResourceRow({ resource }: { resource: ResourcePublic }) {
  const counted = resource.tracking_mode === 'count'
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <div>
        <p className="font-medium text-slate-900">{resource.resource_name}</p>
        {counted ? (
          <p className="text-sm text-slate-700">
            <strong>{resource.available_quantity}</strong> available · {resource.occupied_quantity} occupied ·{' '}
            {resource.total_quantity} total {resource.unit}
          </p>
        ) : (
          resource.operational_status && <OperationalBadge status={resource.operational_status} />
        )}
        <p className="mt-1 text-xs text-slate-500">
          Last updated {timeAgo(resource.last_updated_at)}
          {resource.last_verified_at && ` · capacity verified ${formatDateTime(resource.last_verified_at)}`}
        </p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        <FreshnessBadge status={resource.freshness_status} updatedAt={resource.last_updated_at} />
        <ResourceVerificationBadge status={resource.verification_status} />
      </div>
    </li>
  )
}

export default function PatientHospitalDetailsPage() {
  const { hospitalId = '' } = useParams()
  const { location } = usePatientLocation()
  const point = location ? approximate(location) : undefined
  const hospital = useAsyncData(() => getPublicHospital(hospitalId, point), [hospitalId, point?.lat, point?.lng])
  const departments = useAsyncData(() => getPublicDepartments(hospitalId), [hospitalId])
  const specialists = useAsyncData(() => getPublicSpecialists(hospitalId), [hospitalId])
  const resources = useAsyncData(() => getPublicResources(hospitalId), [hospitalId])
  useLiveReload(resources.reload, {
    types: RESOURCE_EVENTS,
    channel: hospitalId ? channels.publicHospital(hospitalId) : null,
    match: (event) => eventHospitalId(event) === hospitalId,
  })

  if (hospital.loading && !hospital.data) return <LoadingBlock label="Loading hospital…" />
  if (hospital.error) return <ErrorBlock error={hospital.error} onRetry={hospital.reload} />
  if (!hospital.data) return null
  const h = hospital.data
  const grouped = new Map<ResourceCategory, ResourcePublic[]>()
  for (const resource of resources.data ?? []) {
    grouped.set(resource.category, [...(grouped.get(resource.category) ?? []), resource])
  }

  return (
    <div className="space-y-6">
      <Link to="/patient/hospitals" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700">
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to search
      </Link>
      <PageHeader
        title={h.name}
        badges={
          <>
            <HospitalStatusBadge status={h.verification_status} />
            {h.is_simulated && <SyntheticBadge />}
          </>
        }
        description={`${HOSPITAL_TYPE_LABELS[h.hospital_type]} · ${OWNERSHIP_LABELS[h.ownership_type]}`}
        actions={
          <Link
            to={`/patient/emergency/new?hospital=${h.id}`}
            className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700"
          >
            <Siren className="size-4" aria-hidden="true" />
            Request help from this hospital
          </Link>
        }
      />
      <EmergencyNotice compact />

      <Card className="grid gap-4 p-5 text-sm sm:grid-cols-2">
        <div className="space-y-1.5">
          <p className="text-slate-700">{h.address_line}, {h.city}, {h.state} {h.postal_code}</p>
          {h.distance_km !== null && (
            <p className="flex items-center gap-1.5 text-slate-700">
              <Navigation className="size-4" aria-hidden="true" /> {h.distance_km} km away (straight line)
            </p>
          )}
          <p className="flex items-center gap-1.5 text-slate-700">
            <Phone className="size-4" aria-hidden="true" /> {h.phone}
            {h.emergency_phone && ` · Emergency: ${h.emergency_phone}`}
          </p>
          {h.website && (
            <p className="flex items-center gap-1.5">
              <Globe className="size-4" aria-hidden="true" />
              <a href={h.website} target="_blank" rel="noreferrer noopener" className="text-brand-700 underline">
                {h.website}
              </a>
            </p>
          )}
        </div>
        <div className="space-y-1.5 text-slate-700">
          <p className="flex items-center gap-1.5">
            <Siren className="size-4" aria-hidden="true" />
            {h.emergency_services_available ? 'Emergency services available' : 'No emergency services listed'}
          </p>
          <p className="flex items-center gap-1.5">
            <Clock className="size-4" aria-hidden="true" />
            {h.open_24_hours ? 'Open 24 hours' : (h.operating_hours ?? 'Hours not listed')}
          </p>
          <p className="flex items-center gap-1.5">
            <ShieldCheck className="size-4" aria-hidden="true" />
            Registration checked by HealthGrid staff on {formatDateTime(h.verified_at)}
          </p>
        </div>
        {h.description && <p className="text-slate-600 sm:col-span-2">{h.description}</p>}
      </Card>

      <section aria-labelledby="resources-heading">
        <h2 id="resources-heading" className="text-lg font-semibold text-slate-900">Healthcare resources</h2>
        <p className="mt-1 text-xs text-slate-500">
          Reported by the hospital. <strong>Freshness</strong> (clock) shows how recently it was updated;{' '}
          <strong>verification</strong> (shield) shows whether staff checked the capacity. Fresh does not mean verified.
        </p>
        {resources.error ? (
          <ErrorBlock error={resources.error} onRetry={resources.reload} />
        ) : !resources.data ? (
          <LoadingBlock />
        ) : resources.data.length === 0 ? (
          <EmptyBlock title="No resources reported yet" />
        ) : (
          <div className="mt-3 grid gap-4 lg:grid-cols-2">
            {[...grouped.entries()].map(([category, items]) => (
              <Card key={category} className="px-5 py-3">
                <h3 className="pt-1 text-sm font-semibold uppercase tracking-wide text-slate-500">{CATEGORY_LABELS[category]}</h3>
                <ul className="divide-y divide-slate-100">
                  {items.map((resource) => (
                    <ResourceRow key={resource.id} resource={resource} />
                  ))}
                </ul>
              </Card>
            ))}
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="departments-heading">
          <h2 id="departments-heading" className="text-lg font-semibold text-slate-900">Departments</h2>
          {departments.error ? (
            <ErrorBlock error={departments.error} onRetry={departments.reload} />
          ) : !departments.data ? (
            <LoadingBlock />
          ) : departments.data.length === 0 ? (
            <p className="mt-2 text-sm text-slate-600">No departments listed.</p>
          ) : (
            <Card className="mt-3 px-5">
              <ul className="divide-y divide-slate-100">
                {departments.data.map((department) => (
                  <li key={department.id} className="py-3 text-sm">
                    <p className="font-medium text-slate-900">{department.name}</p>
                    <p className="text-slate-600">
                      {department.floor_or_location ?? 'Location not listed'} · {department.specialist_count} specialist(s)
                    </p>
                    {department.description && <p className="text-slate-500">{department.description}</p>}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </section>
        <section aria-labelledby="specialists-heading">
          <h2 id="specialists-heading" className="text-lg font-semibold text-slate-900">Specialists</h2>
          {specialists.error ? (
            <ErrorBlock error={specialists.error} onRetry={specialists.reload} />
          ) : !specialists.data ? (
            <LoadingBlock />
          ) : specialists.data.items.length === 0 ? (
            <p className="mt-2 text-sm text-slate-600">No specialists listed.</p>
          ) : (
            <Card className="mt-3 px-5">
              <ul className="divide-y divide-slate-100">
                {specialists.data.items.map((specialist) => (
                  <li key={specialist.id} className="flex flex-wrap items-start justify-between gap-2 py-3 text-sm">
                    <div>
                      <p className="font-medium text-slate-900">{specialist.full_name}</p>
                      <p className="text-slate-600">
                        {specialist.specialization} · {specialist.department_name}
                      </p>
                      <p className="text-slate-500">
                        {specialist.qualification} · {specialist.experience_years} years · Fee {formatFee(specialist.consultation_fee)}
                      </p>
                    </div>
                    <SpecialistAvailabilityBadge status={specialist.availability_status} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </section>
      </div>
    </div>
  )
}
