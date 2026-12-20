import { ArrowLeft, Phone } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { LocationSharingCard } from '../../components/ambulance/LocationSharingCard'
import { TripActions } from '../../components/ambulance/TripActions'
import { TripPanel } from '../../components/ambulance/TripPanel'
import { Card } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'
import { CAPABILITY_LABELS } from '../../types/ambulance'
import { PRIORITY_LABELS, REQUEST_TYPE_LABELS } from '../../types/emergency'

export default function OperatorAssignmentPage() {
  const { assignmentId = '' } = useParams()
  return (
    <div className="space-y-4">
      <Link
        to="/operator/assignments"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        All assignments
      </Link>
      <PageHeader title="Assignment" />
      <TripPanel assignmentId={assignmentId} showTrail>
        {(detail, setDetail) => (
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="space-y-3 p-4">
              <h2 className="font-semibold text-slate-900">Pickup</h2>
              {detail.patient_contact && (
                <p className="text-sm">
                  {detail.patient_contact.full_name} ·{' '}
                  <a className="inline-flex items-center gap-1 text-brand-700 underline" href={`tel:${detail.patient_contact.contact_phone.replace(/\s/g, '')}`}>
                    <Phone className="size-3.5" aria-hidden="true" />
                    {detail.patient_contact.contact_phone}
                  </a>
                </p>
              )}
              <p className="text-sm text-slate-600">
                {detail.pickup.address ?? `${detail.pickup.latitude.toFixed(5)}, ${detail.pickup.longitude.toFixed(5)}`}
              </p>
              <p className="text-xs text-slate-500">
                {REQUEST_TYPE_LABELS[detail.request.request_type]} · urgency {PRIORITY_LABELS[detail.request.priority]}{' '}
                (patient-reported, not a clinical assessment)
              </p>
              {detail.required_capabilities.length > 0 && (
                <p className="text-sm">
                  <span className="text-slate-500">Equipment requested by the hospital:</span>{' '}
                  {detail.required_capabilities.map((c) => CAPABILITY_LABELS[c]).join(', ')}
                </p>
              )}
              {detail.dispatch_note && (
                <p className="text-sm">
                  <span className="text-slate-500">Dispatcher note:</span> {detail.dispatch_note}
                </p>
              )}
              <TripActions detail={detail} onChange={setDetail} />
            </Card>
            <LocationSharingCard assignmentId={detail.id} allowed={detail.tracking_allowed} />
          </div>
        )}
      </TripPanel>
    </div>
  )
}
