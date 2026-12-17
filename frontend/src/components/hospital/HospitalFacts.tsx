import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS, type HospitalPrivate } from '../../types/hospital'
import { formatDateTime } from '../../utils/format'

/** Read-only summary of the submitted hospital details. */
export function HospitalFacts({ hospital }: { hospital: HospitalPrivate }) {
  const rows: [string, string][] = [
    ['Registration number', hospital.registration_number],
    ['Type', HOSPITAL_TYPE_LABELS[hospital.hospital_type]],
    ['Ownership', OWNERSHIP_LABELS[hospital.ownership_type]],
    ['Official email', hospital.email],
    ['Phone', hospital.phone],
    ['Emergency phone', hospital.emergency_phone ?? '—'],
    ['Website', hospital.website ?? '—'],
    ['Address', `${hospital.address_line}, ${hospital.city}, ${hospital.state} ${hospital.postal_code}, ${hospital.country}`],
    ['Coordinates', `${hospital.latitude.toFixed(5)}, ${hospital.longitude.toFixed(5)}`],
    ['Emergency services', hospital.emergency_services_available ? 'Yes' : 'No'],
    ['Hours', hospital.open_24_hours ? 'Open 24 hours' : (hospital.operating_hours ?? '—')],
    ['Submitted', formatDateTime(hospital.submitted_at)],
  ]
  return (
    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt className="text-slate-500">{label}</dt>
          <dd className="break-words font-medium text-slate-900">{value}</dd>
        </div>
      ))}
    </dl>
  )
}
