import { Ambulance } from 'lucide-react'
import { PortalPlaceholder } from '../../components/PortalPlaceholder'

export default function OperatorViewPage() {
  return (
    <PortalPlaceholder
      icon={<Ambulance className="size-6" aria-hidden="true" />}
      title="Ambulance Operator"
      audience="Ambulance crews · mobile-first view"
      stage={7}
      description="A lightweight, role-protected view inside HealthGrid for ambulance crews. It is not a separate portal."
      plannedCapabilities={[
        'Availability status',
        'Accept or decline assignments',
        'Live GPS location streaming',
        'Route and ETA to patient and hospital',
        'Pickup and arrival status updates',
        'Confirm destination changes',
      ]}
    />
  )
}
