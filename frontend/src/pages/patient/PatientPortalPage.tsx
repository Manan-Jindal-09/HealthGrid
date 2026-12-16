import { UserRound } from 'lucide-react'
import { PortalPlaceholder } from '../../components/PortalPlaceholder'

export default function PatientPortalPage() {
  return (
    <PortalPlaceholder
      icon={<UserRound className="size-6" aria-hidden="true" />}
      title="Patient Portal"
      audience="Patients and families"
      stage={4}
      description="Submit emergency requests, discover nearby hospitals with relevant capabilities and live resource availability, and track ambulance assistance."
      plannedCapabilities={[
        'Registration, login and profile',
        'GPS or map-based location sharing',
        'Emergency request (non-diagnostic categories)',
        'Nearby hospital search and map',
        'Ranked, explained recommendations',
        'Hospital comparison',
        'Ambulance request and live tracking',
        'Request and acceptance status',
      ]}
    />
  )
}
