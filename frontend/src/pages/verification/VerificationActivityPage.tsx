import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router'
import { ActivityLog } from '../../components/audit/ActivityLog'
import { PageHeader } from '../../components/ui/PageHeader'
import { VERIFICATION_AUDIT_FILTERS } from '../../types/audit'

export default function VerificationActivityPage() {
  return (
    <div>
      <Link to="/verification" className="mb-4 inline-flex items-center gap-1 text-sm font-medium text-brand-700">
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to the verification queue
      </Link>
      <PageHeader
        title="Verification activity"
        description="Registrations, resubmissions and verification decisions for hospitals and resources. Entries are permanent and cannot be edited or deleted."
      />
      <ActivityLog actions={VERIFICATION_AUDIT_FILTERS} />
    </div>
  )
}
