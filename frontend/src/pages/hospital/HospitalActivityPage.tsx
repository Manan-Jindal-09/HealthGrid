import { ActivityLog } from '../../components/audit/ActivityLog'
import { PageHeader } from '../../components/ui/PageHeader'
import { HOSPITAL_AUDIT_FILTERS } from '../../types/audit'

export default function HospitalActivityPage() {
  return (
    <div>
      <PageHeader
        title="Activity log"
        description="Recorded actions that concern your hospital: resources, emergency requests, ambulance trips, destination changes and verification decisions. Entries are permanent and cannot be edited or deleted. Sign-in events are not shown here."
      />
      <ActivityLog actions={HOSPITAL_AUDIT_FILTERS} />
    </div>
  )
}
