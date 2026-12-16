import { Building2 } from 'lucide-react'
import { PortalPlaceholder } from '../../components/PortalPlaceholder'

export default function HospitalPortalPage() {
  return (
    <PortalPlaceholder
      icon={<Building2 className="size-6" aria-hidden="true" />}
      title="Hospital Portal"
      audience="Government and private hospitals"
      stage={3}
      description="Manage the hospital profile, departments, specialists and healthcare resources, and coordinate incoming emergency requests and ambulances."
      plannedCapabilities={[
        'Hospital registration and verification',
        'Profile, departments and specialists',
        'Beds, ICU, ventilators and oxygen',
        'Diagnostic and emergency equipment',
        'Resource history and freshness',
        'Accept or reject emergency requests',
        'Incoming ambulance board with ETA',
        'Real-time availability updates',
      ]}
    />
  )
}
