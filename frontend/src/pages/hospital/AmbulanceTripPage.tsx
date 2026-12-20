import { ArrowLeft, Phone } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { TripActions } from '../../components/ambulance/TripActions'
import { TripPanel } from '../../components/ambulance/TripPanel'
import { Card } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'

export default function AmbulanceTripPage() {
  const { assignmentId = '' } = useParams()
  return (
    <div className="space-y-4">
      <Link
        to="/hospital/ambulances/assignments"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        All trips
      </Link>
      <PageHeader title="Ambulance trip" />
      <TripPanel assignmentId={assignmentId} showTrail>
        {(detail, setDetail) => (
          <Card className="space-y-3 p-4">
            <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
              <Link className="text-brand-700 underline" to={`/hospital/requests/${detail.request.id}`}>
                Request {detail.request.request_number}
              </Link>
              {detail.operator && (
                <span>
                  Crew: {detail.operator.full_name}
                  {detail.operator.phone && (
                    <>
                      {' · '}
                      <a className="inline-flex items-center gap-1 text-brand-700 underline" href={`tel:${detail.operator.phone.replace(/\s/g, '')}`}>
                        <Phone className="size-3.5" aria-hidden="true" />
                        {detail.operator.phone}
                      </a>
                    </>
                  )}
                </span>
              )}
            </div>
            <TripActions detail={detail} onChange={setDetail} />
          </Card>
        )}
      </TripPanel>
    </div>
  )
}
