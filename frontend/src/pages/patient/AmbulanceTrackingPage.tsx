import { ArrowLeft } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { TripPanel } from '../../components/ambulance/TripPanel'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { PageHeader } from '../../components/ui/PageHeader'

/** Live tracking of the ambulance assigned to one of the patient's own requests. */
export default function AmbulanceTrackingPage() {
  const { assignmentId = '' } = useParams()
  return (
    <div className="space-y-4">
      <Link
        to="/patient/requests"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        My requests
      </Link>
      <PageHeader
        title="Your ambulance"
        description="The position comes from the crew's device. Times are estimates without live traffic."
      />
      <EmergencyNotice compact />
      <TripPanel assignmentId={assignmentId} pickupLabel="You (pickup)">
        {(detail) => (
          <p className="text-sm">
            <Link className="text-brand-700 underline" to={`/patient/requests/${detail.request.id}`}>
              Request {detail.request.request_number}
            </Link>{' '}
            · going to {detail.hospital.name}
          </p>
        )}
      </TripPanel>
    </div>
  )
}
