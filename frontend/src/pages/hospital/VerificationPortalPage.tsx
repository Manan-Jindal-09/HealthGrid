import { ClipboardCheck } from 'lucide-react'
import { PortalPlaceholder } from '../../components/PortalPlaceholder'

/** Limited area for verification staff (review only; not an admin command center). */
export default function VerificationPortalPage() {
  return (
    <PortalPlaceholder
      icon={<ClipboardCheck className="size-6" aria-hidden="true" />}
      title="Verification"
      audience="HealthGrid verification staff"
      stage={3}
      description="Review hospital registrations and resource verification records. Verification staff can approve, reject or request corrections, but cannot edit hospital data."
      plannedCapabilities={[
        'Queue of pending hospital registrations',
        'Approve, reject or request corrections',
        'Review resource verification records',
        'Review history for every decision',
      ]}
    />
  )
}
